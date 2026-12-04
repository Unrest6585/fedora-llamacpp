# Version is set to the upstream stable release (e.g. 0.7.0) and upstream_tag to
# the bXXXX build that release pins (via its nightly-tag.txt) by the build
# workflow. For local builds, run build.sh which patches both lines automatically.
%global upstream_tag b0
%define _privlibdir %{_libdir}/%{name}

# Numeric build number derived from the bXXXX release tag (e.g. b9413 -> 9413).
# We build from a release tarball, which has no .git, so llama.cpp's cmake would
# otherwise stamp the binaries as "version: 0 (unknown)". Feed it explicitly.
%define llama_build_number %(echo %{upstream_tag} | sed 's/^b//')

Name:           llama-cpp
Version:        0
Release:        3%{?dist}
Summary:        LLM inference engine in C/C++ with Vulkan GPU acceleration
License:        MIT
URL:            https://github.com/ggml-org/llama.cpp
Source0:        https://github.com/ggml-org/llama.cpp/archive/refs/tags/v%{version}.tar.gz
# Prebuilt web UI assets, shipped as a release artifact alongside each tag.
# Bundled into the SRPM so %%build never fetches the UI over the network (see %%prep).
Source1:        https://github.com/ggml-org/llama.cpp/releases/download/%{upstream_tag}/llama-%{upstream_tag}-ui.tar.gz

BuildRequires:  cmake >= 3.14
BuildRequires:  gcc-c++
BuildRequires:  ninja-build
BuildRequires:  vulkan-devel
BuildRequires:  glslc
BuildRequires:  spirv-headers-devel
# HTTPS for model downloads (-hf/-mu) via cpp-httplib; upstream treats OpenSSL as
# optional and would otherwise silently build without it.
BuildRequires:  openssl-devel

Requires:       %{name}-libs%{?_isa} = %{version}-%{release}
Requires:       vulkan-loader

%description
llama.cpp is an LLM inference engine written in C/C++. This build
enables the Vulkan backend for GPU-accelerated inference on any
Vulkan-capable GPU (AMD, Intel, NVIDIA).

%package libs
Summary:        Shared libraries for %{name}
Requires:       vulkan-loader

%description libs
Shared libraries for llama.cpp, including the Vulkan compute backend.
Installed to a private directory to avoid conflicts with other ggml consumers.

%prep
%autosetup -n llama.cpp-%{version}

# Pre-stage the prebuilt web UI so the build never fetches it over the network at
# cmake configure time. Copr builders hit intermittent SSL failures talking to
# huggingface.co; a partial download leaves a zero-byte asset that makes the
# generated ui.cpp contain an illegal zero-size array and breaks the build. We
# bundle the upstream UI release artifact (Source1) and drop it into the UI app's
# dist/ so ui-assets.cmake takes its "pre-built assets" path (priority 1) and
# returns before any download. Upstream moved the app from tools/ui to
# ui/apps/chat in 1.1.0; stage into whichever this tree has. Older artifacts
# omit build.json (the npm vite plugin generates it); synthesize it if missing.
if [ -d ui/apps/chat ]; then ui_dir=ui/apps/chat; else ui_dir=tools/ui; fi
mkdir -p "$ui_dir/dist"
tar -xzf %{SOURCE1} -C "$ui_dir/dist" --strip-components=1
[ -f "$ui_dir/dist/build.json" ] ||
    printf '{"version":"%s"}' '%{upstream_tag}' > "$ui_dir/dist/build.json"

%build
%cmake \
    -DGGML_NATIVE=OFF \
    -DGGML_VULKAN=ON \
    -DGGML_BACKEND_DL=ON \
    -DGGML_CPU_ALL_VARIANTS=ON \
    -DLLAMA_OPENSSL=ON \
    -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_BUILD_IS_DEV=OFF \
    -DLLAMA_BUILD_NUMBER=%{llama_build_number} \
    -DLLAMA_BUILD_COMMIT=%{upstream_tag} \
    -DBUILD_SHARED_LIBS=ON \
    -DCMAKE_INSTALL_RPATH=%{_privlibdir} \
    -DGGML_BACKEND_DIR=%{_privlibdir} \
    -G Ninja
%cmake_build

# Fail rather than ship a llama-server whose web UI 404s: upstream only warns
# when it finds no UI assets (e.g. after moving the UI directory again).
if ! grep -rqs --include=ui.h '^#define LLAMA_UI_HAS_ASSETS 1' %{__cmake_builddir}; then
    echo "ERROR: web UI assets were not embedded into llama-server" >&2
    exit 1
fi

%install
%cmake_install

# Move all shared libraries to private directory to avoid conflicts with
# other ggml consumers (e.g. whisper-cpp-libs) that ship the same libggml*.so
mkdir -p %{buildroot}%{_privlibdir}
# Versioned libraries (libggml.so.0, libllama.so.0, ...) and their soname symlinks.
mv %{buildroot}%{_libdir}/lib*.so.* %{buildroot}%{_privlibdir}/
# Upstream (>= b9294) builds each CLI tool as an unversioned shared library
# (libllama-cli-impl.so, libllama-server-impl.so, ...) whose SONAME is the bare
# filename. These are real runtime libraries, not devel symlinks, so move them
# too -- otherwise the launcher binaries are left with unsatisfiable Requires.
find %{buildroot}%{_libdir} -maxdepth 1 -type f -name '*.so' -exec mv -t %{buildroot}%{_privlibdir}/ {} +

# ld.so.conf drop-in so the dynamic linker finds our private libs
mkdir -p %{buildroot}%{_sysconfdir}/ld.so.conf.d
echo %{_privlibdir} > %{buildroot}%{_sysconfdir}/ld.so.conf.d/%{name}.conf

# Remove devel files (headers, cmake configs, unversioned .so symlinks, pkgconfig).
# Only delete symlinks here: the real .so runtime libraries were moved to the
# private directory above, so anything matching *.so left in %{_libdir} is a
# devel symlink (e.g. libggml.so -> libggml.so.0).
rm -rf %{buildroot}%{_includedir}
rm -rf %{buildroot}%{_libdir}/cmake
rm -rf %{buildroot}%{_libdir}/pkgconfig
find %{buildroot}%{_libdir} -type l -name '*.so' -delete

# Remove everything except llama-* binaries (test-*, convert scripts, and any
# other upstream tools that don't match our package's file list)
find %{buildroot}%{_bindir} -type f ! -name 'llama-*' -delete

%post libs -p /sbin/ldconfig
%postun libs -p /sbin/ldconfig

%files
%license LICENSE
%doc README.md
%{_bindir}/llama-*

%files libs
%license LICENSE
%dir %{_privlibdir}
%{_privlibdir}/lib*.so*
%{_sysconfdir}/ld.so.conf.d/%{name}.conf

%changelog
* Fri Dec 04 2026 Unrest6585 <128709964+Unrest6585@users.noreply.github.com> - 0-3
- Fix the llama-server web UI returning 404 since 1.1.0: upstream moved the UI
  from tools/ui to ui/apps/chat, so the bundled prebuilt UI was staged where the
  build no longer looked and the server was built without it. Stage into
  whichever directory the source tree uses, and fail the build if no UI assets
  end up embedded.
- Drop the ignored LLAMA_CURL option and libcurl-devel; BuildRequire
  openssl-devel explicitly, which upstream now uses for HTTPS downloads and was
  only pulled in indirectly through libcurl-devel.

* Fri Oct 16 2026 Unrest6585 <128709964+Unrest6585@users.noreply.github.com> - 0-2
- Build from the vX.Y.Z release tarball and pass -DLLAMA_BUILD_IS_DEV=OFF, per
  upstream's packaging guidance (docs/release.md), so the version is reported as
  X.Y.Z instead of X.Y.Z-dev

* Fri Oct 16 2026 Unrest6585 <128709964+Unrest6585@users.noreply.github.com> - 0-1
- Version the package after the upstream stable release (e.g. 0.7.0) instead of
  the bXXXX build tag; the pinned bXXXX tag is kept in %%{upstream_tag} and still
  selects the sources and stamps --version.

* Sat Jun 13 2026 Unrest6585 <128709964+Unrest6585@users.noreply.github.com> - b0-1
- Bundle the prebuilt web UI (Source1) and stage it into tools/ui/dist in %%prep,
  and build with -DLLAMA_USE_PREBUILT_UI=OFF, so the build never downloads UI
  assets at configure time. Fixes intermittent failures where a flaky huggingface
  download left a zero-byte asset and produced an uncompilable zero-size array.

* Sat May 30 2026 Unrest6585 <128709964+Unrest6585@users.noreply.github.com> - b0-1
- Stamp build version from the release tag (LLAMA_BUILD_NUMBER/COMMIT) so
  --version reports the build instead of "0 (unknown)"
- Build portable CPU backends via GGML_BACKEND_DL + GGML_CPU_ALL_VARIANTS,
  loaded from the private dir (GGML_BACKEND_DIR), for near-native CPU speed
  on any x86-64 while staying portable

* Fri May 29 2026 Unrest6585 <128709964+Unrest6585@users.noreply.github.com> - b0-1
- Package unversioned libllama-*-impl.so tool libraries (upstream >= b9294)
  in -libs; only delete devel .so symlinks so launcher binaries resolve

* Thu Apr 16 2026 Unrest6585 <128709964+Unrest6585@users.noreply.github.com> - b0-1
- Add missing SPIR-V headers build dependency for Vulkan builds
