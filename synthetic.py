from pathlib import Path
import errno, hashlib, json, os, signal, socket, subprocess, sys, tempfile, time

DATA = b"synthetic-checkpoint-v1\n"
SHA = hashlib.sha256(DATA).hexdigest()
RECEIPT = {"kind": "synthetic-v1", "sha256": SHA}

def child(mode, state):
    if mode == "stage":
        with (state / "data.bin").open("xb") as f:
            f.write(DATA)
            f.flush()
            os.fsync(f.fileno())
        d = os.open(state, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(d)
        finally:
            os.close(d)
        print("staged", flush=True)
        time.sleep(20)
        raise RuntimeError("no interruption")
    if mode == "resume":
        if hashlib.sha256((state / "data.bin").read_bytes()).hexdigest() != SHA:
            return 3
        with (state / "receipt").open("x") as f:
            json.dump(RECEIPT, f)
        return 0
    raise ValueError(mode)

def checkpoint(state):
    base = [sys.executable, "-IB", __file__]
    with subprocess.Popen(base + ["stage", str(state)], stdout=subprocess.PIPE,
                          text=True, start_new_session=True) as p:
        try:
            import select
            if not select.select([p.stdout], [], [], 3)[0] or p.stdout.readline().strip() != "staged":
                raise RuntimeError("no staged data")
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
            assert p.wait(timeout=3) == -signal.SIGKILL
    data = state / "data.bin"
    assert not (state / "receipt").exists()
    assert hashlib.sha256(data.read_bytes()).hexdigest() == SHA
    data.write_bytes(b"synthetic-corrupted")
    assert subprocess.run(base + ["resume", str(state)], timeout=4).returncode == 3
    assert not (state / "receipt").exists()
    data.write_bytes(DATA)
    before = data.stat()
    subprocess.run(base + ["resume", str(state)], check=True, timeout=4)
    assert json.loads((state / "receipt").read_text()) == RECEIPT
    prior_receipt = (state / "receipt").stat()
    dup = subprocess.run(base + ["resume", str(state)], timeout=4, capture_output=True, text=True)
    assert dup.returncode != 0 and "FileExistsError" in dup.stderr
    assert prior_receipt.st_mtime_ns == (state / "receipt").stat().st_mtime_ns
    after = data.stat()
    assert (before.st_ino, before.st_mtime_ns) == (after.st_ino, after.st_mtime_ns)
    print("synthetic checkpoint: stage / SIGKILL / reject corruption / resume PASS")

def boundary():
    cg = Path("/sys/fs/cgroup")
    def read(n): return (cg / n).read_text().strip()
    assert read("memory.max") == str(128 * 1024**2)
    assert read("memory.swap.max") == "0"
    assert read("pids.max") == "16"
    quota, period = map(int, read("cpu.max").split())
    assert 0 < quota <= period
    assert "usage_usec" in read("cpu.stat")
    assert set(os.listdir("/sys/class/net")) == {"lo"}
    assert socket.getaddrinfo("127.0.0.1", 0)
    assert not Path("/var/run/docker.sock").exists()
    assert not Path("/dev/nvidia0").exists()
    assert not (set(os.environ) - {"PATH", "LC_CTYPE"})
    assert not os.access("/synthetic.py", os.W_OK)
    assert not os.access("/", os.W_OK)
    assert not os.access(str(cg / "memory.max"), os.W_OK)
    assert subprocess.check_output([sys.executable, "-IB", "-c",
        "from pathlib import Path; print(Path('/proc/self/cgroup').read_text(),end='')"],
        text=True) == Path("/proc/self/cgroup").read_text()
    fs = os.statvfs("/scratch")
    assert 0 < fs.f_blocks * fs.f_frsize <= 4 * 1024**2
    print("cgroup v2 / mount / child / env / network config smoke PASS")

if __name__ == "__main__":
    if len(sys.argv) == 3:
        sys.exit(child(sys.argv[1], Path(sys.argv[2])))
    if sys.argv[1:] == ["--self-test"]:
        with tempfile.TemporaryDirectory() as d:
            checkpoint(Path(d))
    elif not sys.argv[1:]:
        boundary()
        checkpoint(Path("/scratch"))
    else:
        sys.exit(2)
