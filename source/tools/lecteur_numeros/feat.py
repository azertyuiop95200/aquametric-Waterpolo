import numpy as np, cv2
from skimage.feature import hog
def prep(img, crop=0.62, size=40):
    """centre de la vignette (le bonnet), gris, contraste normalisé ; bonnet clair -> inversé (chiffre clair sur fond sombre)"""
    h=img.shape[0]; c=int(h*(1-crop)/2)
    g=cv2.cvtColor(img[c:h-c,c:h-c],cv2.COLOR_BGR2GRAY)
    g=cv2.resize(g,(size,size),interpolation=cv2.INTER_AREA if g.shape[0]>size else cv2.INTER_CUBIC).astype(np.float32)
    ctr=g[size//4:3*size//4,size//4:3*size//4]
    if np.median(ctr)>130: g=255-g
    g=(g-g.mean())/(g.std()+1e-3)
    return g
def feats(imgs):
    out=[]
    for im in imgs:
        g=prep(im)
        f1=hog(g,orientations=9,pixels_per_cell=(5,5),cells_per_block=(2,2),feature_vector=True)
        out.append(f1)
    return np.array(out,np.float32)
