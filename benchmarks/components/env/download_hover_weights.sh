set -uo pipefail
. <work>/env/activate_torch.sh
mkdir -p $TT/cache/hover_net $TT/cache/hover_next
cd $TT/cache/hover_net
gdown 1SbSArI3KOOWHxRlxnjchO7_MbWzB4lNR -O hovernet_fast_pannuke_type_tf2pytorch.tar || echo "gdown pannuke FAILED"
gdown 1FtoTDDnuZShZmQujjaFSLVJLD5sAh2_P -O hovernet_original_consep_type_tf2pytorch.tar || echo "gdown consep FAILED"
ls -la
cd $TT/cache/hover_next
for m in pannuke_convnextv2_tiny_1 lizard_convnextv2_tiny; do
  [ -d $m ] && continue
  curl -sSL -m 600 -o $m.zip "https://zenodo.org/records/10635618/files/$m.zip" && python -c "import zipfile,sys; zipfile.ZipFile('$m.zip').extractall('.')" && rm -f $m.zip || echo "zenodo $m FAILED"
done
ls -la
for m in pannuke_convnextv2_tiny_1 lizard_convnextv2_tiny; do ln -sfn $TT/cache/hover_next/$m $TT/src/hover_next_inference/$m; done
du -sh $TT/cache/hover_net $TT/cache/hover_next
