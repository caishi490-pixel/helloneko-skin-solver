from PIL import Image
import numpy as np
a=np.asarray(Image.open('ref.png').convert('RGB')).min(2)<230
def spans(y):
 return [(int(i),int(j-1)) for i,j in np.diff(np.r_[False,a[y],False].astype(int)).nonzero()[0].reshape(-1,2) if j-i>=6]
