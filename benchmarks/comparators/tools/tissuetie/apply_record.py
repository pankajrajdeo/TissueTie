import json, sys
import numpy as np
from tissuetie.transforms import apply_transform

doc = json.load(open(sys.argv[1]))
xy = np.load(sys.argv[2])
np.save(sys.argv[3], apply_transform(doc, xy))
