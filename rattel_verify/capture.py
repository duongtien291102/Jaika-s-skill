"""Bounded child protocol buffers. Raw bytes stay in process memory."""
import threading


class Capture:
    def __init__(self, limit, *streams):
        self.limit = limit
        self.buffers = [bytearray() for _ in streams]
        self.total = 0
        self.overflow = False
        self.failed = False
        self.lock = threading.Lock()
        self.readers = [threading.Thread(target=self._read, args=(stream, chunk), daemon=True)
                        for stream, chunk in zip(streams, self.buffers)]
        for reader in self.readers:
            reader.start()

    def _read(self, stream, buffer):
        try:
            with stream:
                while data := stream.read1(4096):
                    with self.lock:
                        if self.total + len(data) > self.limit:
                            self.overflow = True
                        elif not self.overflow:
                            buffer.extend(data)
                            self.total += len(data)
        except OSError:
            with self.lock:
                self.failed = True

    def collect(self):
        for reader in self.readers:
            reader.join(timeout=.5)
        if self.failed or any(reader.is_alive() for reader in self.readers):
            raise OSError("OUTPUT_PIPE_UNAVAILABLE")
        return tuple(bytes(buffer) for buffer in self.buffers)


def start_input(proc, data):
    def send():
        try:
            with proc.stdin:
                if data:
                    proc.stdin.write(data)
        except OSError:
            pass
    writer = threading.Thread(target=send, daemon=True)
    writer.start()
    return writer
