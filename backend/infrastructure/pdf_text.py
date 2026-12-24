"""Text of a PDF, read in a process of its own: MuPDF holds the interpreter's lock while it draws a page, and a 2 KB
file can ask for hours of drawing or gigabytes of text. Run as `python pdf_text.py PAGES CHARACTERS < file.pdf`."""
import resource
import subprocess
import sys

SECONDS, MEMORY = 15, 256 * 1024 * 1024  # of processor time; the host has 512 MB for everything
TIMEOUT = 60  # on a clock: the host gives a tenth of a processor
MAX_PDF_PAGES, MAX_TEXT = 100, 200_000


def read(content: bytes) -> str:
    """Raises ValueError for a file that cannot be read within the limits."""
    try:
        done = subprocess.run([sys.executable, '-I', __file__, str(MAX_PDF_PAGES), str(MAX_TEXT)], input=content, capture_output=True, timeout=TIMEOUT,
                              env={})  # nothing of the server's configuration reaches the parser
    except subprocess.TimeoutExpired:
        raise ValueError('the PDF takes too long') from None
    if done.returncode != 0:
        raise ValueError('damaged, encrypted or too heavy PDF')
    return done.stdout.decode('utf-8', errors='ignore')


def main(max_pages: int, max_text: int) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    import pymupdf
    length = 0
    with pymupdf.open(stream=sys.stdin.buffer.read(), filetype='pdf') as document:
        for number, page in enumerate(document):
            text = page.get_text('text')[:max_text]
            sys.stdout.buffer.write(text.encode('utf-8', errors='ignore') + b'\n')
            length += len(text)
            if number + 1 >= max_pages or length >= max_text:
                break


if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]))
