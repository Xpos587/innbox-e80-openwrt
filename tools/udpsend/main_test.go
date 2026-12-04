// SPDX-License-Identifier: GPL-2.0-only
package main

import (
	"bytes"
	"net"
	"os/exec"
	"path/filepath"
	"strconv"
	"testing"
	"time"
)

func TestSender(t *testing.T) {
	for _, s := range []string{"", "1..2.3", "1.2.3.", "256.1.1.1", "1.2.3.4.5", "::1", "::ffff:192.0.2.1"} {
		if _, err := ip4(s); err == nil {
			t.Fatalf("accepted invalid IPv4 %q", s)
		}
	}
	addr, err := ip4("192.0.2.1")
	if err != nil || addr != [4]byte{192, 0, 2, 1} {
		t.Fatal(addr, err)
	}
	binary := filepath.Join(t.TempDir(), "udpsend")
	if out, err := exec.Command("go", "build", "-o", binary, ".").CombinedOutput(); err != nil {
		t.Fatalf("build: %v: %s", err, out)
	}
	listener, err := net.ListenPacket("udp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	port := listener.LocalAddr().(*net.UDPAddr).Port
	for _, payload := range [][]byte{nil, bytes.Repeat([]byte{1}, 65508)} {
		cmd := exec.Command(binary, "127.0.0.1", "9")
		cmd.Stdin = bytes.NewReader(payload)
		if err := cmd.Run(); err == nil {
			t.Fatal("accepted empty/oversized payload")
		}
	}
	packet := append(bytes.Repeat([]byte{255}, 6), bytes.Repeat([]byte{0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff}, 16)...)
	cmd := exec.Command(binary, "127.0.0.1", strconv.Itoa(port))
	cmd.Stdin = bytes.NewReader(packet)
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("send: %v: %s", err, out)
	}
	listener.SetReadDeadline(time.Now().Add(3 * time.Second))
	buf := make([]byte, 1024)
	n, _, err := listener.ReadFrom(buf)
	if err != nil || !bytes.Equal(buf[:n], packet) {
		t.Fatal("magic packet mismatch", n, err)
	}
}
