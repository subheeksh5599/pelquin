#!/bin/bash
# Makes a throw-away Ubuntu with KVM, such as one of GitHub's runners, a virtax cluster of one. Not for a computer you keep.
set -euo pipefail
version=${VIRTAX_VERSION:-0.1.28}
from=https://storage.googleapis.com/virtax-releases/releases/$version
say() { printf '\n== %s (%s s)\n' "$*" "$SECONDS"; }
stop() { echo "$*" >&2; exit 1; }
[ "${CI:-}" = true ] || stop "this changes the computer it runs on, so it only runs in CI"

say "The computer"
echo "$(nproc) processors ($(lscpu | sed -n 's/^Model name: *//p')), $(free -g | awk '/^Mem/ { print $2 }') GB, Linux $(uname -r)"
sudo modprobe kvm_amd 2> /dev/null || sudo modprobe kvm_intel 2> /dev/null || true
[ -e /dev/kvm ] || stop "there is no /dev/kvm"
[ "${RUNNER_ENVIRONMENT:-}" != github-hosted ] || sudo rm -rf /usr/local/lib/android /usr/share/dotnet /usr/share/swift /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache/CodeQL
free=$(df --output=avail -BG /var/lib | tr -dc 0-9)
echo "$free GB of the disk are free"
[ "$free" -ge 34 ] || stop "that is too little"

say "SSH to itself"
command -v sshd > /dev/null || { sudo apt-get update -qq; sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server > /dev/null; }
sudo systemctl start ssh
read -r card ip < <(ip -j route get 1.1.1.1 | jq -r '.[0] | "\(.dev) \(.prefsrc)"')
install -d -m 700 ~/.ssh
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/id_ed25519
cat ~/.ssh/id_ed25519.pub >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
chmod go-w ~
ssh-keyscan -H "$ip" >> ~/.ssh/known_hosts 2> /dev/null
ssh -n -o BatchMode=yes "$USER@$ip" 'sudo -n true'

say "virtax $version"
mkdir -p ~/virtax && cd ~/virtax
curl -fsSL --retry 5 "$from/SHA256SUMS" -o SHA256SUMS
for f in virtax-install-linux-x86_64 vx-linux-x86_64.tar.gz; do
  curl -fsSLO --retry 5 "$from/$f"
  grep " $f\$" SHA256SUMS | sha256sum -c
done
chmod +x virtax-install-linux-x86_64
tar xzf vx-linux-x86_64.tar.gz
sudo install -m 755 "$(find . -name vx -type f | head -1)" /usr/local/bin/vx
./virtax-install-linux-x86_64 init --example single-node
sed -i "s/ubuntu@192\.0\.2\.10/$USER@$ip/; s/192\.0\.2\.10/$ip/g; s/^outside = .*/outside = \"$card\"/
  s/^version = .*/version = \"$version\"/; s/^size = \"64GiB\"/size = \"$((free - 22))GiB\"/" cluster.toml
./virtax-install-linux-x86_64 up cluster.toml < /dev/null
(umask 077; echo "export VIRTAX_API=$ip VIRTAX_API_KEY=$(cat .virtax-state/api-key)" > ~/virtax.env)
. ~/virtax.env
if sudo iptables -nL DOCKER-USER > /dev/null 2>&1; then  # Docker's firewall would keep the machines from the internet
  sudo iptables -I DOCKER-USER -s 10.64.0.0/10 -j ACCEPT
  sudo iptables -I DOCKER-USER -d 10.64.0.0/10 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
fi
vx node list
say "Ready"
