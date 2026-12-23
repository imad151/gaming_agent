"""Extra HTTP headers for third-party builds served by the harness's asset server (only for
paths under assets/thirdparty/, so the competition games are served exactly as on Kaggle):
  * Content-Encoding for precompressed Unity WebGL files (*.br, *.gz)
  * cross-origin isolation (COOP/COEP/CORP) for threaded Godot / Emscripten builds
Applied by ggalab.thirdparty.harness to its copy of gga/browser.py."""
from __future__ import annotations

ENCODINGS = ((".br", "br"), (".gz", "gzip"))


def patch_handler(cls) -> None:
    if getattr(cls, "_ggalab_patched", False):
        return
    orig_guess, orig_end = cls.guess_type, cls.end_headers

    def guess_type(self, path):
        p = str(path).replace("\\", "/")
        self._gl_tp = "/thirdparty/" in p
        self._gl_enc = None
        if self._gl_tp:
            for ext, enc in ENCODINGS:
                if p.endswith(ext):
                    self._gl_enc, p = enc, p[: -len(ext)]
                    break
            if p.endswith(".wasm"):
                return "application/wasm"
        return orig_guess(self, p)

    def end_headers(self):
        if getattr(self, "_gl_tp", False):
            if self._gl_enc:
                self.send_header("Content-Encoding", self._gl_enc)
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        orig_end(self)

    cls.guess_type, cls.end_headers, cls._ggalab_patched = guess_type, end_headers, True
