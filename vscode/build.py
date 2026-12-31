"""Packs the extension: python3 vscode/build.py [OUT.vsix]. Then: code --install-extension pelquin.vsix"""
import json
import os
import sys
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.realpath(__file__))
FILES = ("package.json", "extension.js", "launch.example.json")
with open(f"{HERE}/package.json") as f:
    about = json.load(f)
MANIFEST = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="{about['name']}" Version="{about['version']}" Publisher="{about['publisher']}"/>
    <DisplayName>{escape(about['displayName'])}</DisplayName>
    <Description xml:space="preserve">{escape(about['description'])}</Description>
    <Categories>{','.join(about['categories'])}</Categories>
    <Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="{about['engines']['vscode']}"/></Properties>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>
"""
TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""
out = sys.argv[1] if len(sys.argv) > 1 else "pelquin.vsix"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("extension.vsixmanifest", MANIFEST)
    z.writestr("[Content_Types].xml", TYPES)
    for name in FILES:
        z.write(f"{HERE}/{name}", f"extension/{name}")
print(out)
