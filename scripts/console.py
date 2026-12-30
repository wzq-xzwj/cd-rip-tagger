"""Console output that survives any Windows locale."""
import sys


def utf8_stdio():
    """Force UTF-8 on stdout/stderr.

    Windows consoles and pipes default to the locale code page (cp1252 on an
    English system), which cannot encode CJK titles: printing one raises
    UnicodeEncodeError and aborts the whole run. A real Windows console is
    served through the Unicode API anyway, so this only changes what a pipe
    or redirected file receives. Anything still unshowable is replaced
    instead of raised.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")
