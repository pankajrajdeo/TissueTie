import os
import sys

sys.path.insert(0, "<work>/comparators/code/common")
import prep_xenium as P

P.A = "<benchmark_archive>/heldout/sets"
P.main(sys.argv[1])
