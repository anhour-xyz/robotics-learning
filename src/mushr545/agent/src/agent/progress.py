"""A one-line progress bar on stderr, for the scripts that run many model calls.

    bar = Progress(total, workers, unit="runs")
    bar.update(done, failed)   # after each job finishes
    bar.finish()               # end the line

It is drawn only when stderr is a terminal, and redrawn in place. It is kept
narrower than the terminal, because a line that wraps can't be redrawn.
"""
import os
import shutil
import sys
import time


def clock(secs):
    return "{}:{:02d}".format(int(secs) // 60, int(secs) % 60)


class Progress(object):
    def __init__(self, total, workers=1, unit="runs", failed_label="failed",
                 stream=None):
        self.total = max(1, total)
        self.workers = workers
        self.unit = unit
        self.failed_label = failed_label
        self.stream = stream or sys.stderr
        self.started = time.time()
        self.on = self.stream.isatty()

    def update(self, done, failed=None):
        if not self.on:
            return
        elapsed = time.time() - self.started
        # The first jobs finish together (workers at a time), so wait for a
        # few before guessing the time left.
        left = ", ~{} left".format(clock(elapsed / done * (self.total - done))) \
            if done >= min(self.total, 2 * self.workers) else ""
        text = " {}/{} {}".format(done, self.total, self.unit)
        if failed is not None:
            text += ", {} {}".format(failed, self.failed_label)
        text += ", {}{}".format(clock(elapsed), left)
        try:  # measure the terminal the bar is drawn on
            cols = os.get_terminal_size(self.stream.fileno()).columns - 1
        except (OSError, ValueError, AttributeError):
            cols = shutil.get_terminal_size((80, 24)).columns - 1
        width = max(0, min(30, cols - len(text) - 2))
        line = text
        if width >= 5:
            filled = width * done // self.total
            line = "[" + "#" * filled + "-" * (width - filled) + "]" + text
        self.stream.write("\r\x1b[K" + line[:cols])
        self.stream.flush()

    def finish(self):
        if self.on:
            self.stream.write("\n")
            self.stream.flush()
