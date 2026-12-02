"""Generate a demo QR v3 knit chart: 29x29 + 4-module quiet zone = 37x37 modules,
each module = 2 wales x 3 courses -> 74 x 111. NOT the official sample CSV."""
import sys, segno
text = sys.argv[1] if len(sys.argv) > 1 else "https://younach.example/yarncalc"
out = sys.argv[2] if len(sys.argv) > 2 else "samples/demo-qr-v3-74x111.csv"
q = segno.make_qr(text, version=3, error="m", boost_error=False)
rows = [[int(bool(v)) for v in r] for r in q.matrix_iter(scale=1, border=4)]
with open(out, "w") as f:
    for r in rows:
        line = ",".join(str(v) for v in r for _ in range(2))
        for _ in range(3):
            f.write(line + "\n")
print(out)
