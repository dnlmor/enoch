"""PDFium (behind pypdfium2) is not thread-safe.

Uploads are validated on request threads while earlier uploads are parsed in
background threads; concurrent PDFium calls corrupt memory and crash the
process. Every PDFium call in Enoch therefore runs under this one lock.
"""

import threading

PDFIUM_LOCK = threading.Lock()
