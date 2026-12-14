. <work>/env/common.sh
cd $TT/src
[ -d PHARAOH ] || git clone --depth 1 https://github.com/yaosicong1999/PHARAOH.git
cd PHARAOH && git log -1 --format='%H %cd'
ls; ls version_5.0_macos_linux | head -40
cat install_conda_env.sh 2>/dev/null | head -60 || find . -name "install_conda_env.sh" | head
find . -maxdepth 2 -name "*.sh" | head
head -20 LICENSE
