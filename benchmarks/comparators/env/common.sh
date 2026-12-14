export TT=<work>
export CMP=$TT/comparators
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
export LC_ALL=C PYTHONNOUSERSITE=1 MPLBACKEND=Agg PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export TMPDIR=$CMP/tmp
mkdir -p $TMPDIR $CMP/logs
