/* E80 passive flight recorder. Linux/libc only; never executes a command. */
#define _GNU_SOURCE
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define RAM "/var/run/e80-capture"
#define DISK "/overlay/log/e80-capture"
#define SLOTS 24
#define SAMPLE 8192
#define KERNEL 131072
#define POST 131072
#define LIMIT (512*1024)
/* ponytail: fixed-size rings; increase only with a measured memory budget. */
struct state {
    unsigned magic, slot, count, seen, initial_ready, post_done, post_ready;
    uint64_t cursor, first, last_fault, pending_until, first_us, freeze_ms, retry_at;
    char boot[40], event[128];
};
static struct state st;
static char root[512]="", kernel[KERNEL], post[POST];
static size_t nkernel, npost;
static unsigned sample_ms=5000, post_ms=30000, retry_ms=30000;
static uint64_t reserve_kib=2048, next_sample, startup_us;
static int resuming;
static volatile sig_atomic_t stop, wake;
static int had_cursor, failed, kfd=-1, reader_failed;

static uint64_t ms(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000+t.tv_nsec/1000000;
}
static void path(char *out,size_t cap,const char *rel) {
    if (snprintf(out,cap,"%s%s",root,rel)>=(int)cap) { fprintf(stderr,"path too long\n"); exit(2); }
}
static int load(const char *rel,void *buf,size_t cap) {
    char p[1024]; path(p,sizeof p,rel);
    int fd=open(p,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0) return -1;
    ssize_t n=read(fd,buf,cap); int e=errno; close(fd); errno=e; return (int)n;
}
static int syncdir(const char *rel) {
    char p[1024]; path(p,sizeof p,rel); int fd=open(p,O_DIRECTORY|O_RDONLY|O_NOFOLLOW);
    if(fd<0) return -1;
    int r=fsync(fd),e=errno; close(fd); errno=e; return r;
}
static int put(const char *rel,const void *buf,size_t n,int durable) {
    char p[1024],tmp[1050]; path(p,sizeof p,rel); snprintf(tmp,sizeof tmp,"%s.new",p);
    int fd=open(tmp,O_WRONLY|O_CREAT|O_TRUNC|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC,0600);
    if(fd<0) return -1;
    struct stat s; int ok=fstat(fd,&s)==0 && S_ISREG(s.st_mode);
    const char *b=buf; size_t off=0;
    while(ok && off<n) { ssize_t w=write(fd,b+off,n-off); if(w<=0) ok=0; else off+=(size_t)w; }
    if(ok && durable && fsync(fd)) ok=0;
    int e=errno; if(close(fd)) {ok=0; e=errno;}
    if(ok && rename(tmp,p)) {ok=0; e=errno;}
    if(!ok) unlink(tmp);
    errno=e; return ok?0:-1;
}
static int mkdirs(const char *rel) {
    char p[1024]; path(p,sizeof p,rel);
    for(char *q=p+1;;q++) if(*q=='/' || !*q) {
        char c=*q; *q=0;
        struct stat s;
        if(lstat(p,&s)) { if(errno!=ENOENT || mkdir(p,0700)) return -1; }
        else if(!S_ISDIR(s.st_mode)) {
            /* OpenWrt's trusted /var -> tmp alias; fixture roots stay confined. */
            if(root[0] || strcmp(p,"/var") || !S_ISLNK(s.st_mode) || stat(p,&s) || !S_ISDIR(s.st_mode)){errno=ENOTDIR;return -1;}
        }
        *q=c; if(!c) return 0;
    }
}
static void ring(char *b,size_t *n,size_t cap,const char *s,size_t z) {
    if(z>cap) {s+=z-cap; z=cap;}
    if(*n+z>cap) {
        size_t drop=*n+z-cap;
        while(drop<*n && b[drop-1]!='\n') drop++;
        memmove(b,b+drop,*n-drop); *n-=drop;
    }
    memcpy(b+*n,s,z); *n+=z;
}
static void note(const char *fmt,...) {
    char b[512]; va_list ap; va_start(ap,fmt); int n=vsnprintf(b,sizeof b,fmt,ap); va_end(ap);
    if(n<0)return;
    size_t z=(size_t)n<sizeof b?(size_t)n:sizeof b-1;
    ring(kernel,&nkernel,KERNEL,b,z);
    if(st.pending_until) ring(post,&npost,POST,b,z);
    fprintf(stderr,"%.*s",(int)z,b);
}
static void save(void) {
    if(put(RAM "/state",&st,sizeof st,0) || put(RAM "/kernel",kernel,nkernel,0))
        fprintf(stderr,"capture: RAM checkpoint failed: %s\n",strerror(errno));
}
static void status(void) {
    char b[512]; int n=snprintf(b,sizeof b,"boot=%s\nfirst=%"PRIu64"\nlast_us=%"PRIu64"\nevent=%s\ninitial_ready=%u\npost_ready=%u\nerror=%d\n",st.boot,st.first,st.last_fault,st.event,st.initial_ready,st.post_ready,failed);
    if(put(RAM "/status",b,(size_t)n,0)) fprintf(stderr,"capture: status failed\n");
}
static void field(char *b,size_t *n,const char *rel) {
    if(*n>SAMPLE-256)return;
    int k=snprintf(b+*n,SAMPLE-*n,"\n=== %s ===\n",rel); if(k<0)return; *n+=(size_t)k;
    size_t room=SAMPLE-*n-100;
    size_t quota=!strcmp(rel,"/proc/interrupts")?1536:!strcmp(rel,"/proc/meminfo")?768:1024;
    if(room>quota)room=quota;
    int z=load(rel,b+*n,room);
    if(z<0) k=snprintf(b+*n,SAMPLE-*n,"[read-error errno=%d %s]\n",errno,strerror(errno));
    else { *n+=(size_t)z; k=snprintf(b+*n,SAMPLE-*n,"\n[read-bytes=%d%s]\n",z,(size_t)z==room?" truncated-or-exact-cap":""); }
    if(k>0)*n+=(size_t)k;
}
static void sample(void) {
    char b[SAMPLE],rel[256],p[1024],phy[64]=""; uint64_t start=ms();
    size_t n=(size_t)snprintf(b,sizeof b,"sample boot=%s start_ms=%"PRIu64"\n",st.boot,start);
    field(b,&n,"/proc/uptime");field(b,&n,"/proc/interrupts");field(b,&n,"/proc/meminfo");
    path(p,sizeof p,"/sys/bus/pci/devices/0001:01:00.0/ieee80211"); DIR *d=opendir(p);
    if(d) {
        struct dirent *e; int count=0;
        while((e=readdir(d))) if(!strncmp(e->d_name,"phy",3) && strspn(e->d_name+3,"0123456789")==strlen(e->d_name+3) && strlen(e->d_name)>3) {
            count++; if(strlen(e->d_name)<sizeof phy) strcpy(phy,e->d_name);
        }
        closedir(d); if(count!=1) phy[0]=0;
    }
    if(!*phy) n+=(size_t)snprintf(b+n,sizeof b-n,"[target phy missing/ambiguous]\n");
    else {
        const char *files[]={"runtime-pm","runtime_pm_stats","xmit-queues","rx-queues"};
        for(unsigned i=0;i<4;i++) {
            snprintf(rel,sizeof rel,"/sys/kernel/debug/ieee80211/%s/mt76/%s",phy,files[i]); field(b,&n,rel);
        }
    }
    if(n<SAMPLE-100) n+=(size_t)snprintf(b+n,sizeof b-n,"\nend_ms=%"PRIu64" duration_ms=%"PRIu64"\n",ms(),ms()-start);
    snprintf(rel,sizeof rel,RAM "/sample-%02u",st.slot);
    if(!put(rel,b,n,0)) {st.slot=(st.slot+1)%SLOTS; if(st.count<SLOTS)st.count++;}
    else note("[sample publish failed errno=%d]\n",errno);
    if(st.pending_until) ring(post,&npost,POST,b,n);
    save();
}
static int owned(const char *s) {
    if(strncmp(s,"event-",6))return 0;
    const char *p=s+6;
    for(int i=0;i<36;i++) if(!p[i] || (i==8||i==13||i==18||i==23 ? p[i]!='-' : !strchr("0123456789abcdef",p[i])))return 0;
    p+=36; if(*p++!='-' || !*p)return 0;
    return strspn(p,"0123456789")==strlen(p);
}
static int recover_pending(void) {
    char p[1024];path(p,sizeof p,DISK);DIR *d=opendir(p);if(!d)return errno==ENOENT?0:-1;
    struct dirent *e;int result=0;
    while((e=readdir(d))) if(!strncmp(e->d_name,".pending-",9) && owned(e->d_name+9)) {
        if(!strcmp(e->d_name+9,st.event) && !st.initial_ready)continue;
        char from[1280],to[1280];struct stat s;
        snprintf(from,sizeof from,"%s/%s",p,e->d_name);snprintf(to,sizeof to,"%s/%s",p,e->d_name+9);
        if(lstat(from,&s) || !S_ISDIR(s.st_mode)) {result=-1;break;}
        if(!lstat(to,&s)){errno=EEXIST;result=-1;break;}
        if(errno!=ENOENT || rename(from,to) || syncdir(DISK)){result=-1;break;}
        note("[recovered interrupted staging %s; absent ready.txt means incomplete initial capture]\n",e->d_name+9);
    }
    closedir(d);return result;
}
static const char *event_files[]={"meta.txt","pre.txt","kernel.txt","post.txt","ready.txt","meta.txt.new","pre.txt.new","kernel.txt.new","post.txt.new","ready.txt.new"};
static int safe_bundle(const char *p) {
    DIR *d=opendir(p);if(!d)return 0;struct dirent *e;int safe=1;
    while((e=readdir(d))) {
        if(!strcmp(e->d_name,".") || !strcmp(e->d_name,".."))continue;
        int found=0;for(unsigned i=0;i<10;i++)if(!strcmp(event_files[i],e->d_name))found=1;
        char f[1600];struct stat s;snprintf(f,sizeof f,"%s/%s",p,e->d_name);
        if(!found || lstat(f,&s) || !S_ISREG(s.st_mode))safe=0;
    }
    closedir(d);return safe;
}
/* Retire only strictly named, fixed-file bundles, AFTER new data is durable.
 * Incomplete bundles are eligible too: three interrupted writes must not disable capture. */
static int prune(unsigned keep) {
    char p[1024],old[256]="";path(p,sizeof p,DISK);DIR *d=opendir(p);if(!d)return errno==ENOENT?0:-1;
    struct dirent *e;unsigned count=0;time_t oldest=0;
    while((e=readdir(d))) if(owned(e->d_name)) {
        char full[1280];struct stat s;snprintf(full,sizeof full,"%s/%s",p,e->d_name);
        if(lstat(full,&s) || !S_ISDIR(s.st_mode))continue;
        count++;
        if(strcmp(e->d_name,st.event) && safe_bundle(full) && (!old[0] || s.st_mtime<oldest)) {
            snprintf(old,sizeof old,"%s",e->d_name);oldest=s.st_mtime;
        }
    }
    closedir(d);if(count<=keep)return 0;
    if(!*old){errno=ENOSPC;return -1;}
    char dir[1280];snprintf(dir,sizeof dir,"%s/%s",p,old);
    for(unsigned i=0;i<10;i++) {
        char full[1400];snprintf(full,sizeof full,"%s/%s",dir,event_files[i]);
        if(unlink(full) && errno!=ENOENT)return -1;
    }
    if(rmdir(dir))return -1;
    note("[retired oldest owned bundle %s; replacement already staged]\n",old);
    if(syncdir(DISK))return -1;
    return prune(keep);
}
static int space(void) {
    char p[1024]; path(p,sizeof p,DISK); struct statvfs v;
    if(statvfs(p,&v))return -1;
    if((uint64_t)v.f_bavail*v.f_frsize < reserve_kib*1024+LIMIT){errno=ENOSPC;return -1;}
    return 0;
}
static char pinned[SLOTS*SAMPLE];
static int pin_initial(void) {
    char rel[256],b[SAMPLE];size_t n=0;
    for(unsigned i=0;i<st.count;i++) {
        snprintf(rel,sizeof rel,RAM "/sample-%02u",(st.slot+SLOTS-st.count+i)%SLOTS);
        int z=load(rel,b,sizeof b);if(z>0){memcpy(pinned+n,b,(size_t)z);n+=(size_t)z;}
    }
    if(put(RAM "/first-pre",pinned,n,0) || put(RAM "/first-kernel",kernel,nkernel,0) ||
       put(RAM "/pinned-event",st.event,strlen(st.event),0))return -1;
    return 0;
}
static int commit_initial(void) {
    char stage[256],dest[256],rel[300],meta[1024],tag[128];
    int z=load(RAM "/pinned-event",tag,sizeof tag-1);if(z<0)return -1;tag[z]=0;
    if(strcmp(tag,st.event)){errno=EUCLEAN;return -1;}
    snprintf(dest,sizeof dest,DISK "/%s",st.event);
    char full[1024];path(full,sizeof full,dest);struct stat sb;
    if(!lstat(full,&sb)) {
        snprintf(rel,sizeof rel,"%s/ready.txt",dest);
        if(!S_ISDIR(sb.st_mode) || load(rel,tag,sizeof tag)<=0){errno=EUCLEAN;return -1;}
        return syncdir(dest) || syncdir(DISK) ? -1 : 0;
    }
    if(mkdirs(DISK) || recover_pending() || space())return -1;
    snprintf(stage,sizeof stage,DISK "/.pending-%s",st.event);
    path(full,sizeof full,stage);
    if(mkdir(full,0700) && (errno!=EEXIST || lstat(full,&sb) || !S_ISDIR(sb.st_mode)))return -1;
    int n=snprintf(meta,sizeof meta,"format=2\nboot=%s\nfirst_seq=%"PRIu64"\nfirst_us=%"PRIu64"\nfreeze_ms=%"PRIu64"\nsample_ms=%u\npost_ms=%u\ninitial_state=ready.txt present means durably committed\npost_state=post.txt absent means not finalized; contents describe gaps/early termination\nkernel_history=bounded; startup/gap markers are authoritative\n",st.boot,st.first,st.first_us,st.freeze_ms,sample_ms,post_ms);
    snprintf(rel,sizeof rel,"%s/meta.txt",stage);if(put(rel,meta,(size_t)n,1))return -1;
    z=load(RAM "/first-pre",pinned,sizeof pinned);if(z<0)return -1;
    snprintf(rel,sizeof rel,"%s/pre.txt",stage);if(put(rel,pinned,(size_t)z,1))return -1;
    z=load(RAM "/first-kernel",pinned,KERNEL);if(z<0)return -1;
    snprintf(rel,sizeof rel,"%s/kernel.txt",stage);if(put(rel,pinned,(size_t)z,1))return -1;
    snprintf(rel,sizeof rel,"%s/ready.txt",stage);if(put(rel,"initial capture committed\n",26,1) || syncdir(stage))return -1;
    /* Retire old evidence only AFTER the replacement has been fully staged. */
    if(prune(2))return -1;
    char target[1024];path(target,sizeof target,dest);
    if(rename(full,target) || syncdir(DISK))return -1;
    note("[durable first fault seq=%"PRIu64" event=%s]\n",st.first,st.event);return 0;
}
static int commit_post(void) {
    char rel[300],p[1024];struct stat s;
    snprintf(rel,sizeof rel,DISK "/%s/post.txt",st.event);path(p,sizeof p,rel);
    if(!lstat(p,&s)) {
        if(!S_ISREG(s.st_mode)){errno=EPERM;return -1;}
        snprintf(rel,sizeof rel,DISK "/%s",st.event);return syncdir(rel);
    }
    if(errno!=ENOENT || space() || put(rel,post,npost,1))return -1;
    snprintf(rel,sizeof rel,DISK "/%s",st.event);return syncdir(rel);
}
static void retry_commit(void) {
    if(!st.event[0])return;
    if(!st.initial_ready && commit_initial())goto error;
    st.initial_ready=1;
    if(st.post_done && !st.post_ready) {if(commit_post())goto error;st.post_ready=1;}
    failed=0;st.retry_at=0;save();status();return;
error:
    failed=errno?errno:EIO;st.retry_at=ms()+retry_ms;
    note("[capture commit FAILED event=%s errno=%d %s; first data pinned in RAM, retry_ms=%u]\n",st.event,failed,strerror(failed),retry_ms);
    save();status();
}
static void finish_post(const char *reason) {
    if(!st.pending_until)return;
    note("[post end: %s]\n",reason);
    st.pending_until=0;st.post_done=1;
    if(put(RAM "/post",post,npost,0)){failed=errno;note("[post checkpoint failed errno=%d]\n",errno);}
    save();retry_commit();
}
static void record(const char *b,size_t n,int seed) {
    (void)seed;
    uint64_t seq,usec;unsigned priority;int off=0;
    if(sscanf(b,"%u,%"SCNu64",%"SCNu64",%*[^;];%n",&priority,&seq,&usec,&off)!=3 || !off){note("[malformed kernel record]\n");return;}
    if(had_cursor && seq<=st.cursor)return;
    if(had_cursor && seq!=st.cursor+1)note("[kernel sequence gap after=%"PRIu64" next=%"PRIu64"]\n",st.cursor,seq);
    st.cursor=seq;had_cursor=1;st.seen=1;
    ring(kernel,&nkernel,KERNEL,b,n);
    if(st.pending_until)ring(post,&npost,POST,b,n);
    const char *m=b+off;unsigned cmd,inner;int used=0;
    if(sscanf(m,"mt7615e 0001:01:00.0: Message %x (seq %u) timeout%n",&cmd,&inner,&used)!=2 || !used || (m[used] && m[used]!='\n'))return;
    if(!resuming && usec<startup_us){note("[historical timeout seq=%"PRIu64" not a fresh trigger]\n",seq);return;}
    if(!st.event[0] || (st.initial_ready && st.post_ready && usec>st.last_fault && usec-st.last_fault>=300000000ULL)) {
        finish_post("new incident");
        snprintf(st.event,sizeof st.event,"event-%s-%"PRIu64,st.boot,seq);st.first=seq;st.first_us=usec;st.freeze_ms=ms();
        st.initial_ready=st.post_done=st.post_ready=0;st.retry_at=0;failed=0;npost=0;
        char header[180];int z=snprintf(header,sizeof header,"post event=%s\n",st.event);ring(post,&npost,POST,header,(size_t)z);
        /* Replace the previous incident checkpoint BEFORE publishing pending state. */
        if(put(RAM "/post",post,npost,0) || put(RAM "/post-event",st.event,strlen(st.event),0) || pin_initial()) {failed=errno;note("[pin first data failed errno=%d]\n",errno);}
        st.pending_until=ms()+post_ms;save();retry_commit();
    }
    st.last_fault=usec;save();status();
}
static void drain(int seed) {
    char b[16384]; ssize_t n;
    /* A bounded batch keeps sampling/signals responsive even under a log storm. */
    for(unsigned i=0;i<4096;i++) {
        n=read(kfd,b,sizeof b-1);
        if(n<0) {if(errno==EINTR)continue;if(errno==EPIPE){note("[kernel reader EPIPE: records overwritten]\n");continue;}if(errno!=EAGAIN){note("[kernel reader errno=%d]\n",errno);reader_failed=1;}break;}
        if(!n){note("[kernel reader EOF; supervisor restart required]\n");reader_failed=1;break;}
        b[n]=0;
        /* Real /dev/kmsg returns one record; fixture FIFOs can batch lines. */
        char *p=b,*end; while((end=memchr(p,'\n',(size_t)(b+n-p)))) {record(p,(size_t)(end-p+1),seed);p=end+1;}
        if(p<b+n)record(p,(size_t)(b+n-p),seed);
    }
    save();
}
static void signal_handler(int sig) {if(sig==SIGUSR1)wake=1;else stop=1;}
static int control_socket(int server) {
    struct sockaddr_un a={.sun_family=AF_UNIX};
    char p[1024]; path(p,sizeof p,RAM "/control");
    if(strlen(p)>=sizeof a.sun_path){errno=ENAMETOOLONG;return -1;}
    strcpy(a.sun_path,p);
    int fd=socket(AF_UNIX,SOCK_STREAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);if(fd<0)return -1;
    if(server) {unlink(p);if(bind(fd,(struct sockaddr *)&a,sizeof a) || listen(fd,8)){close(fd);return -1;}}
    else if(connect(fd,(struct sockaddr *)&a,sizeof a) && errno!=EINPROGRESS){close(fd);return -1;}
    return fd;
}
static int ack(void) {
    int fd=control_socket(0);if(fd<0)return 1;
    struct pollfd f={.fd=fd,.events=POLLIN};char b[512];
    int n=poll(&f,1,1800)>0?(int)recv(fd,b,sizeof b-1,0):-1;close(fd);
    if(n<=0)return 1;
    b[n]=0;
    if(strncmp(b,"OK ",3)){fprintf(stderr,"%s",b);return 1;}
    fputs(b+3,stdout);return 0;
}
static void reply(int listener) {
    /* Local socket avoids signalling an unrelated process through a stale PID. */
    drain(0);
    for(int i=0;i<8;i++) {
        int fd=accept4(listener,NULL,NULL,SOCK_NONBLOCK|SOCK_CLOEXEC);if(fd<0)break;
        char b[512],rel[300],ready[8];
        snprintf(rel,sizeof rel,DISK "/%s/ready.txt",st.event);
        uint64_t now=ms()*1000;
        int good=st.initial_ready && st.event[0] && st.last_fault<=now && now-st.last_fault<120000000 && load(rel,ready,sizeof ready)>0;
        int n=snprintf(b,sizeof b,good?"OK " DISK "/%s\n":"ERROR capture not durably ready (%s)\n",good?st.event:strerror(failed?failed:ENODATA));
        send(fd,b,(size_t)n,MSG_NOSIGNAL|MSG_DONTWAIT);close(fd);
    }
}
int main(int argc,char **argv) {
    int request=0;startup_us=ms()*1000;
    for(int i=1;i<argc;i++) {
        if(!strcmp(argv[i],"--freeze")){request=1;continue;}
        if(i+1==argc){fprintf(stderr,"missing option value\n");return 2;}
        const char *key=argv[i],*v=argv[++i]; char *end; unsigned long long num=strtoull(v,&end,10);
        if(!strcmp(key,"--root")) {if(*v!='/' || strlen(v)>=sizeof root-1)return 2;snprintf(root,sizeof root,"%s",v);size_t l=strlen(root);while(l && root[l-1]=='/')root[--l]=0;}
        else if(*end || !num)return 2;
        else if(!strcmp(key,"--sample-ms") && num<=60000)sample_ms=(unsigned)num;
        else if(!strcmp(key,"--post-ms") && num<=120000)post_ms=(unsigned)num;
        else if(!strcmp(key,"--retry-ms") && num<=60000)retry_ms=(unsigned)num;
        else if(!strcmp(key,"--reserve-kib") && num<=UINT32_MAX)reserve_kib=num;
        else return 2;
    }
    if(request)return ack();
    if(mkdirs(RAM)){perror("RAM directory");return 1;}
    char p[1024];path(p,sizeof p,RAM "/lock");int lock=open(p,O_RDWR|O_CREAT|O_NOFOLLOW,0600);
    if(lock<0 || flock(lock,LOCK_EX|LOCK_NB)){fprintf(stderr,"capture singleton unavailable\n");return 1;}
    char boot[40];int n=load("/proc/sys/kernel/random/boot_id",boot,sizeof boot-1);if(n<=0)return 1;boot[n]=0;boot[strcspn(boot,"\n")]=0;
    char test[128];snprintf(test,sizeof test,"event-%s-0",boot);if(!owned(test))return 1;
    int resumed=load(RAM "/state",&st,sizeof st)==sizeof st && st.magic==0xe80ca002 && !strcmp(st.boot,boot) && st.slot<SLOTS && st.count<=SLOTS;
    if(!resumed){memset(&st,0,sizeof st);st.magic=0xe80ca002;strcpy(st.boot,boot);}
    else {had_cursor=st.seen;n=load(RAM "/kernel",kernel,sizeof kernel);if(n>0)nkernel=(size_t)n;}
    if(recover_pending() || prune(3))note("[interrupted staging recovery/retention failed errno=%d]\n",errno);
    resuming=resumed;
    if(st.pending_until || (st.post_done && !st.post_ready)) {
        n=load(RAM "/post",post,sizeof post);if(n>0)npost=(size_t)n;
        char identity[128];int z=load(RAM "/post-event",identity,sizeof identity-1);if(z>=0)identity[z]=0;
        if(z<0 || strcmp(identity,st.event)){npost=0;note("[post checkpoint missing/mismatched; gap]\n");}
        if(st.pending_until)finish_post("collector restarted; post gap possible");
    }
    note("[reader %s boot=%s at_ms=%"PRIu64"; pre-start history may be incomplete]\n",resumed?"resumed":"started",boot,ms());
    snprintf(p,sizeof p,"%ld\n",(long)getpid());if(put(RAM "/pid",p,strlen(p),0))return 1;
    struct sigaction sa={0};sa.sa_handler=signal_handler;sigaction(SIGUSR1,&sa,NULL);sigaction(SIGTERM,&sa,NULL);sigaction(SIGINT,&sa,NULL);
    path(p,sizeof p,"/dev/kmsg");kfd=open(p,O_RDONLY|O_NONBLOCK|O_CLOEXEC);if(kfd<0){perror("kmsg");return 1;}
    int listener=control_socket(1);if(listener<0){perror("control socket");return 1;}
    drain(!resumed);sample();next_sample=ms()+sample_ms;status();
    while(!stop && !reader_failed) {
        struct pollfd f[2]={{.fd=kfd,.events=POLLIN},{.fd=listener,.events=POLLIN}};
        uint64_t now=ms();int wait=next_sample>now?(int)(next_sample-now):0;if(wait>200)wait=200;
        int r=poll(f,2,wait);if(r>0 && (f[0].revents&(POLLIN|POLLERR)))drain(0);
        if(r>0 && (f[0].revents&POLLHUP)){usleep(100000);}
        if(r>0 && (f[1].revents&POLLIN))reply(listener);
        if(wake){wake=0;drain(0);status();}
        if(ms()>=next_sample){sample();next_sample=ms()+sample_ms;if(st.pending_until && put(RAM "/post",post,npost,0))note("[post checkpoint failed]\n");}
        if(st.pending_until && ms()>=st.pending_until)finish_post("window completed");
        if(st.retry_at && ms()>=st.retry_at)retry_commit();
    }
    finish_post("collector stopped early; post incomplete");save();close(kfd);close(lock);return reader_failed?1:0;
}
