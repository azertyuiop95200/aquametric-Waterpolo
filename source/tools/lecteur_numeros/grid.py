"""Planche d'étiquetage : 40 vignettes (5 x 8) agrandies à 128 px, numérotées, + pré-lecture du lecteur actuel."""
import sys
import numpy as np, cv2
sys.path.insert(0, '/home/claude/aquametric-waterpolo/source')
from tracking3d import num_cnn
f, page, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
z = np.load(f, allow_pickle=True)
X = z['X']
N_ = 24
idx = list(range(page * N_, min(len(X), page * N_ + N_)))
R = num_cnn.Reader.load()
P = R.proba([X[i] for i in idx]) if idx else []
S = 200
img = np.full((4 * (S + 18), 6 * S, 3), 255, np.uint8)
for j, i in enumerate(idx):
    r, c = divmod(j, 6)
    y0 = r * (S + 18)
    img[y0:y0 + S, c * S:(c + 1) * S] = cv2.resize(X[i], (S, S), interpolation=cv2.INTER_CUBIC)
    lab = R.classes[int(P[j].argmax())]
    cv2.putText(img, f"{j}:{lab} {P[j].max():.1f} e{int(z['meta'][i][4])}", (c * S + 2, y0 + S + 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 200), 1)
cv2.imwrite(out, img, [cv2.IMWRITE_JPEG_QUALITY, 88])
print(len(X), len(idx))
