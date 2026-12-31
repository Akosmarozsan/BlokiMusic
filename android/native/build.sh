#!/usr/bin/env bash
# Builds FFmpeg, ffprobe and QuickJS for Android (API 24) from their official sources.
#   build.sh <arm64-v8a|x86_64> <target folder>
# They are programs, but carry lib*.so names: Android starts a program only from the app's native library folder,
# and only such files get there. The libraries they use are linked in; FFmpeg stays LGPL.
# Needs: ANDROID_NDK_HOME, cmake, pkg-config, and nasm for x86_64.
set -euo pipefail

# folder  SHA-256  address
# FFmpeg's hash was recorded from the archive whose PGP signature is good, by the FFmpeg release signing key
# FCF986EA15E6E293A5644F10B4322F04D67658D8.
SOURCES='
ffmpeg  464beb5e7bf0c311e68b45ae2f04e9cc2af88851abb4082231742a74d97b524c  https://ffmpeg.org/releases/ffmpeg-8.1.2.tar.xz
quickjs 28bcd89aa3683fd2a946537e5ce3f11cc46b5cbf3383c7561aaef3df5ff9f1dd  https://github.com/quickjs-ng/quickjs/archive/refs/tags/v0.18.0.tar.gz
lame    9e429838b6f7d222c1c8b13aba22adf51a3dbb5e85ef835a1a9dc3d17967bb11  https://downloads.sourceforge.net/project/lame/lame/4.1/lame-4.1.tar.gz
ogg     83e6704730683d004d20e21b8f7f55dcb3383cdf84c0daedf30bde175f774638  https://github.com/xiph/ogg/releases/download/v1.3.6/libogg-1.3.6.tar.gz
vorbis  0e982409a9c3fc82ee06e08205b1355e5c6aa4c36bca58146ef399621b0ce5ab  https://github.com/xiph/vorbis/releases/download/v1.3.7/libvorbis-1.3.7.tar.gz
opus    bf0b97ec7a65890b8db90ef94c4d6c18de12584c3085031953a10986f5917745  https://github.com/xiph/opus/archive/refs/tags/v1.6.1.tar.gz
'
OPUS_VERSION=1.6.1      # the tag archive does not say it

abi=${1:?usage: build.sh <arm64-v8a|x86_64> <target folder>}
case $abi in
    arm64-v8a) arch=aarch64 ;;
    x86_64) arch=x86_64 ;;
    *) echo "unknown ABI: $abi" >&2; exit 1 ;;
esac
mkdir -p "${2:?target folder missing}"
out=$(cd "$2" && pwd)

ndk=${ANDROID_NDK_HOME:?ANDROID_NDK_HOME is not set}
tools=$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin
triple=$arch-linux-android
cc=$tools/${triple}24-clang
page='-Wl,-z,max-page-size=16384'
jobs=$(nproc)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
prefix=$work/prefix
mkdir -p "$prefix/lib"

while read -r name sha url; do
    [ -n "$name" ] || continue
    curl -fL --retry 3 --retry-all-errors -sS -o "$work/$name.tar" "$url"
    echo "$sha  $work/$name.tar" | sha256sum -c -
    mkdir "$work/$name"
    tar -xf "$work/$name.tar" -C "$work/$name" --strip-components=1
done <<< "$SOURCES"

cmake_build() {     # <source> <target> [cmake options]
    local source=$1 target=$2
    shift 2
    cmake -S "$source" -B "$source/out" -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
        -DANDROID_ABI="$abi" -DANDROID_PLATFORM=android-24 -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_POLICY_VERSION_MINIMUM=3.5 "$@"
    cmake --build "$source/out" --target "$target" --parallel "$jobs"
}

cd "$work/lame"
./configure --host="$triple" --prefix="$prefix" --disable-shared --with-pic --disable-frontend --disable-decoder \
    CC="$cc" AR="$tools/llvm-ar" RANLIB="$tools/llvm-ranlib"
make -s -j"$jobs" install

cmake_build "$work/ogg" install
cmake_build "$work/vorbis" install -DOGG_INCLUDE_DIR="$prefix/include" -DOGG_LIBRARY="$prefix/lib/libogg.a"
cmake_build "$work/opus" install -DOPUS_PACKAGE_VERSION="$OPUS_VERSION"

# the NDK has zlib both ways; with only the archive in our folder the linker takes that one
cp "$ndk/toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/$triple/libz.a" "$prefix/lib/"

cd "$work/ffmpeg"
unset PKG_CONFIG_PATH
export PKG_CONFIG_LIBDIR=$prefix/lib/pkgconfig
./configure --target-os=android --arch="$arch" --enable-cross-compile --cc="$cc" --cxx="$cc++" \
    --ar="$tools/llvm-ar" --nm="$tools/llvm-nm" --ranlib="$tools/llvm-ranlib" --strip="$tools/llvm-strip" \
    --pkg-config=pkg-config --pkg-config-flags=--static \
    --extra-cflags="-I$prefix/include" --extra-ldflags="-L$prefix/lib $page" --extra-libs=-lm \
    --enable-zlib --enable-libmp3lame --enable-libopus --enable-libvorbis --enable-jni --enable-mediacodec \
    --disable-network --disable-doc --disable-ffplay --disable-indevs --enable-indev=lavfi --disable-outdevs \
    || { tail -n 60 ffbuild/config.log >&2; exit 1; }
licence=$(grep '^#define FFMPEG_LICENSE ' config.h)
echo "$licence"
[[ $licence == *'"LGPL '* ]] || { echo 'FFmpeg would not be LGPL' >&2; exit 1; }
make -s -j"$jobs" ffmpeg ffprobe

cmake_build "$work/quickjs" qjs_exe -DCMAKE_EXE_LINKER_FLAGS="$page"    # its toolchain file does not take LDFLAGS

cp "$work/ffmpeg/ffmpeg" "$work/libffmpeg.so"
cp "$work/ffmpeg/ffprobe" "$work/libffprobe.so"
cp "$work/quickjs/out/qjs" "$work/libqjs.so"

# what Android would refuse, or would not find on the phone, stops the build here
for file in "$work"/lib{ffmpeg,ffprobe,qjs}.so; do
    "$tools/llvm-strip" "$file"
    load=$("$tools/llvm-readelf" -lW "$file" | grep ' LOAD ')
    dynamic=$("$tools/llvm-readelf" -d "$file")
    needed=$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<< "$dynamic")
    printf '== %s\n%s\nNEEDED: %s\n' "${file##*/}" "$load" "$(echo $needed)"
    if awk '$NF != "0x4000"' <<< "$load" | grep -q .; then
        echo "${file##*/}: a LOAD segment is not aligned to 16 KB" >&2; exit 1
    fi
    for library in $needed; do
        case $library in
            libc.so | libm.so | libdl.so | liblog.so | libandroid.so | libmediandk.so) ;;
            *) echo "${file##*/}: needs $library, which is not a system library" >&2; exit 1 ;;
        esac
    done
    if grep -q TEXTREL <<< "$dynamic"; then
        echo "${file##*/}: has text relocations" >&2; exit 1
    fi
done

cp "$work"/lib{ffmpeg,ffprobe,qjs}.so "$out/"
ls -l "$out"
