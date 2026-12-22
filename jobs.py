# SPDX-License-Identifier: GPL-3.0-or-later
"""Local job queue derived from MANTRA BAWK FM."""
import queue
import threading
import time
from providers import Discard


class Jobs:
    def __init__(self):
        self.mail=queue.Queue()
        self.token=threading.Event()
        self.lock=threading.Lock()

    def cancel(self):
        self.token.set()
        self.token=threading.Event()

    def submit(self,work):
        self.cancel()
        token=self.token
        def worker():
            start=time.monotonic()
            try:
                with self.lock:
                    if token.is_set():
                        return
                    value=work(token)
                msg=(value,round(time.monotonic()-start,2))
            except Discard:
                msg=(None,"Expired")
            except Exception as exc:
                msg=(None,str(exc) if type(exc) is ValueError else "Unavailable · check providers")
            if not token.is_set():
                self.mail.put((token,msg))
        threading.Thread(target=worker,daemon=False).start()

    def poll(self):
        while True:
            try:
                token,msg=self.mail.get_nowait()
            except queue.Empty:
                return None
            if token is self.token:
                return msg
