# The app bundles LibRaw, Little CMS and their runtime dependencies.
BREW ?= /opt/homebrew
PYTHON ?= python3
.NOTPARALLEL:
APP := build/Hemolumen.app/Contents
LIBS := libraw/lib/libraw_r.25.dylib libomp/lib/libomp.dylib jpeg-turbo/lib/libjpeg.8.dylib little-cms2/lib/liblcms2.2.dylib

# Honor the newest required runtime among the libraries actually being linked.
export MACOSX_DEPLOYMENT_TARGET := $(shell $(PYTHON) scripts/bundle-os.py --target $(addprefix $(BREW)/opt/,$(LIBS)))

# Where `make install-cli` puts the `hemolumen` command. It has to be on your PATH.
BIN ?= $(HOME)/.local/bin

.PHONY: all app run check check-live install-cli skill check-layers check-pictures check-metal check-performance check-window verify
all: app

# Without --lto, Blood 0.0.23 calls small functions of its standard library (is_nan, to_f16) once per
# pixel instead of building them into the loops, and a photo takes about 15% more work.
build/hemolumen: src/*/*.blood native/*.c native/*.m native/*.h scripts/bundle-os.py package.blood package.lock Makefile
	mkdir -p build
	blood build hemolumen.main --lto thin -o $@

app: build/hemolumen packaging/Info.plist
	mkdir -p $(APP)/MacOS $(APP)/Frameworks $(APP)/Resources
	cp packaging/Info.plist $(APP)/Info.plist
	cp build/hemolumen $(APP)/MacOS/Hemolumen
	for l in $(LIBS); do cp -fL $(BREW)/opt/$$l $(APP)/Frameworks/ && chmod u+w $(APP)/Frameworks/$$(basename $$l); done
	cp -f $(BREW)/opt/little-cms2/LICENSE $(APP)/Resources/LittleCMS-LICENSE
	cp -f $(BREW)/opt/libraw/LICENSE.LGPL $(APP)/Resources/LibRaw-LICENSE.LGPL
	cp -f $(BREW)/opt/libraw/COPYRIGHT $(APP)/Resources/LibRaw-COPYRIGHT
	cp -f LICENSE LICENSES/CDDL-1.0.txt $(APP)/Resources/
	for f in $(APP)/MacOS/Hemolumen $(APP)/Frameworks/*.dylib; do \
	  otool -L $$f | awk '/\/opt\/homebrew|\/usr\/local/{print $$1}' | while read d; do \
	    install_name_tool -change $$d @executable_path/../Frameworks/$$(basename $$d) $$f 2>/dev/null; done; done
	for f in $(APP)/Frameworks/*.dylib; do install_name_tool -id @executable_path/../Frameworks/$$(basename $$f) $$f 2>/dev/null; codesign --force --sign - $$f; done
	$(PYTHON) scripts/bundle-os.py "$(APP)" "$(REQUIRE_MACOS)"
	codesign --force --sign - build/Hemolumen.app
	codesign --verify --strict --deep build/Hemolumen.app

.PHONY: models check-models bench-models
models:
	uv run --no-project --python 3.12 --with coremltools==9.0 --with onnx==1.24.0 --with numpy==2.5.5 scripts/install-models.py

bench-models:
	mkdir -p build
	clang -O3 -fobjc-arc -Wall -Wextra -Werror -framework Foundation -framework CoreML -framework Vision -framework CoreImage -framework CoreVideo -framework CoreGraphics -framework ImageIO scripts/bench-models.m native/models.m native/vision.m -o build/bench-models
	build/bench-models
	HEMOLUMEN_ML_CPU=1 build/bench-models

check-models: app
	$(PYTHON) scripts/check-models.py "$(APP)/MacOS/Hemolumen" build/photo-sources/2414.ARW

run: app
	open build/Hemolumen.app

# The command is the app itself, so this is a link to it.
install-cli: app
	mkdir -p $(BIN)
	ln -sfn "$(CURDIR)/$(APP)/MacOS/Hemolumen" "$(BIN)/hemolumen"
	"$(BIN)/hemolumen" --version

# The guide for agents is kept in src/cli/skill.blood, and this copy of it is for `npx skills add`.
skill: build/hemolumen
	build/hemolumen skill > skills/hemolumen/SKILL.md

# Commands against an open window: make check-live PHOTOS=folder-with-raws
check-live: build/hemolumen
	$(PYTHON) scripts/check-live.py build/hemolumen "$(PHOTOS)"

check: build/hemolumen
	blood check
	$(PYTHON) scripts/check-google.py
	$(PYTHON) scripts/lint.py
	$(PYTHON) scripts/architecture.py
	blood test
	build/hemolumen skill | cmp - skills/hemolumen/SKILL.md

# RAW_FIXTURES may point to an offline copy of tests/photos/sources.tsv's originals.
PHOTO_CHECK = $(PYTHON) scripts/check-photos.py --app "$(APP)/MacOS/Hemolumen" $(if $(RAW_FIXTURES),--photos "$(RAW_FIXTURES)") $(if $(REQUIRE_METAL),--require-metal)

check-layers:
	$(PYTHON) scripts/architecture.py

check-pictures: app
	$(PHOTO_CHECK) pictures

check-metal: app
	$(PHOTO_CHECK) pictures --require-metal

check-performance: app
	$(PHOTO_CHECK) performance

# Use the actual paths on a mounted volume and keep edits/cache in a disposable home.
.PHONY: bench-drive
bench-drive: app
	@test -d "$(PHOTOS)" || { echo 'Set PHOTOS to a folder containing RAW photos'; exit 1; }
	@set -eu; d=$$(mktemp -d); trap 'rm -rf "$$d"' EXIT; mkdir "$$d/out"; \
	HEMOLUMEN_HOME="$$d/home" "$(APP)/MacOS/Hemolumen" --tour "$(PHOTOS)" "$$d/out"

check-window: app
	$(PHOTO_CHECK) window

verify: check app
	$(PHOTO_CHECK) all

# For a trusted Apple silicon runner with Metal, Xcode, uv and installed models.
.PHONY: verify-hardware check-quality
verify-hardware: REQUIRE_METAL=1
verify-hardware: verify check-models check-quality

check-quality: app
	VECLIB_MAXIMUM_THREADS=1 uv run --no-project --python 3.12 --with numpy==2.5.5 --with scipy==1.18.1 scripts/train-denoise.py --check
	uv run --no-project --python 3.12 --with numpy==2.5.5 --with Pillow==13.0.0 scripts/check-film.py --app "$(APP)/MacOS/Hemolumen"
