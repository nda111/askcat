"""A PDF of one page with some words on it, made here: for the tests that have a PDF read"""
import io


def pdf(words: str) -> bytes:
    b, objs = io.BytesIO(), []
    stream = f'BT /F1 24 Tf 40 100 Td ({words}) Tj ET'.encode()
    parts = [b'<</Type/Catalog/Pages 2 0 R>>', b'<</Type/Pages/Kids[3 0 R]/Count 1>>', b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>', b'<</Length %d>>stream\n%s\nendstream' % (len(stream), stream), b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
    b.write(b'%PDF-1.4\n')
    for i, p in enumerate(parts, 1):
        objs.append(b.tell()); b.write(b'%d 0 obj' % i + p + b'endobj\n')
    at = b.tell()
    b.write(b'xref\n0 6\n0000000000 65535 f \n' + b''.join(b'%010d 00000 n \n' % o for o in objs) + b'trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % at)
    return b.getvalue()
