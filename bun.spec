%global debug_package %{nil}

%ifarch x86_64
%global bun_upstream_arch x64
%else
%ifarch aarch64
%global bun_upstream_arch aarch64
%endif
%endif

Name:           bun
Version:        %{bun_version}
Release:        1%{?dist}
Summary:        Fast JavaScript runtime, package manager, bundler and test runner
License:        MIT
URL:            https://bun.sh/
Packager:       Ehab El-Gedawy <ehabsas@gmail.com>

ExclusiveArch:  x86_64 aarch64
Source0:        bun-linux-%{bun_upstream_arch}.zip
Source1:        LICENSE

BuildRequires:  unzip

%description
Bun is a fast all-in-one JavaScript runtime, package manager, bundler,
and test runner. This RPM packages the official prebuilt Linux binary
published by the Bun upstream project.

%prep
%setup -q -c -T
unzip -q %{SOURCE0} -d .
cp -p %{SOURCE1} LICENSE

%build
# The upstream release binary is packaged as-is; no compilation is performed.

%install
install -Dpm0755 "bun-linux-%{bun_upstream_arch}/bun" \
    "%{buildroot}%{_bindir}/bun"
install -Dpm0644 LICENSE \
    "%{buildroot}%{_licensedir}/%{name}/LICENSE"

%check
test "$("%{buildroot}%{_bindir}/bun" --version)" = "%{version}"

%files
%{_bindir}/bun
%license %{_licensedir}/%{name}/LICENSE

%changelog
# Generated at build time from packaging/changelogs/*.txt.
