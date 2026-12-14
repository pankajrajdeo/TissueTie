import sys

sys.path.insert(0, "<work>/comparators/code/common")
import prep_xenium as P

P.A = "<benchmark_archive>/heldout/sets"
P.OUT = "<work>/validation/V9/xen"
P.main(sys.argv[1])
