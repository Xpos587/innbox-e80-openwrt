package main

// udpsend: send one datagram from stdin to dotted-quad HOST PORT over UDP.
// Built with raw syscalls (no net package) so it works on this firmware's
// TCP-only busybox nc and can set SO_BROADCAST.

import (
	"fmt"
	"io"
	"net/netip"
	"os"
	"strconv"
	"syscall"
)

func ip4(s string) ([4]byte, error) {
	addr, err := netip.ParseAddr(s)
	if err != nil || !addr.Is4() {
		return [4]byte{}, fmt.Errorf("bad IPv4 address %q", s)
	}
	return addr.As4(), nil
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: udpsend HOST PORT  (payload on stdin)")
		os.Exit(2)
	}
	addr, err := ip4(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, "udpsend:", err)
		os.Exit(2)
	}
	port, err := strconv.Atoi(os.Args[2])
	if err != nil || port < 1 || port > 65535 {
		fmt.Fprintln(os.Stderr, "udpsend: bad port", os.Args[2])
		os.Exit(2)
	}
	buf, err := io.ReadAll(io.LimitReader(os.Stdin, 65508))
	if err != nil || len(buf) == 0 || len(buf) > 65507 {
		fmt.Fprintln(os.Stderr, "udpsend: payload must be 1..65507 bytes")
		os.Exit(1)
	}
	fd, err := syscall.Socket(syscall.AF_INET, syscall.SOCK_DGRAM, 0)
	if err != nil {
		fmt.Fprintln(os.Stderr, "udpsend: socket:", err)
		os.Exit(1)
	}
	defer syscall.Close(fd)
	if err := syscall.SetsockoptInt(fd, syscall.SOL_SOCKET, syscall.SO_BROADCAST, 1); err != nil {
		fmt.Fprintln(os.Stderr, "udpsend: broadcast opt:", err)
		os.Exit(1)
	}
	sa := &syscall.SockaddrInet4{Port: port, Addr: addr}
	if err := syscall.Sendto(fd, buf, 0, sa); err != nil {
		fmt.Fprintln(os.Stderr, "udpsend: sendto:", err)
		os.Exit(1)
	}
}
