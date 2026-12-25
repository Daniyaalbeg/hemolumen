# Lumen is written in Blood. LibRaw (brew install libraw) is its one outside library, and the app
# carries its own copy of it and of the libraries LibRaw needs.
BREW ?= /opt/homebrew
APP := build/Lumen.app/Contents
LIBS := libraw/lib/libraw_r.25.dylib libomp/lib/libomp.dylib jpeg-turbo/lib/libjpeg.8.dylib little-cms2/lib/liblcms2.2.dylib

.PHONY: all app run check
all: app

build/lumen: src/*.blood native/*.c package.blood
	mkdir -p build
	blood build lumen.main -o $@

app: build/lumen packaging/Info.plist
	mkdir -p $(APP)/MacOS $(APP)/Frameworks $(APP)/Resources
	cp packaging/Info.plist $(APP)/Info.plist
	cp build/lumen $(APP)/MacOS/Lumen
	for l in $(LIBS); do cp -fL $(BREW)/opt/$$l $(APP)/Frameworks/ && chmod u+w $(APP)/Frameworks/$$(basename $$l); done
	cp -f $(BREW)/opt/libraw/LICENSE.LGPL $(APP)/Resources/LibRaw-LICENSE.LGPL
	cp -f $(BREW)/opt/libraw/COPYRIGHT $(APP)/Resources/LibRaw-COPYRIGHT
	for f in $(APP)/MacOS/Lumen $(APP)/Frameworks/*.dylib; do \
	  otool -L $$f | awk '/\/opt\/homebrew|\/usr\/local/{print $$1}' | while read d; do \
	    install_name_tool -change $$d @executable_path/../Frameworks/$$(basename $$d) $$f 2>/dev/null; done; done
	for f in $(APP)/Frameworks/*.dylib; do install_name_tool -id @executable_path/../Frameworks/$$(basename $$f) $$f 2>/dev/null; codesign --force --sign - $$f; done
	codesign --force --sign - build/Lumen.app
	codesign --verify --strict --deep build/Lumen.app

run: app
	open build/Lumen.app

check:
	blood check
	blood lint
	blood test
