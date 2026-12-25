from __future__ import annotations
import os
from enum import Enum
import hashlib
from urllib.request import urlopen

BYTE_ORDER = "little"

relativeSourceRoot = "lua/AdvancedOS/disk1"
scriptPath = os.path.dirname(os.path.realpath(__file__))

assert os.path.isfile(os.path.join(scriptPath, "createPackages.py")), "somehow detecting the acluadev folder failed"  # sanity check
basePackagePath = os.path.join(scriptPath, relativeSourceRoot).replace("\\","/")
print("Package source path is at: " + basePackagePath)

# clear output folder
packageOutPath = os.path.realpath(os.path.join(scriptPath, "packageOut"))
for root, dirs, files in os.walk(packageOutPath):
    for f in files:
        os.unlink(os.path.join(root,f))
os.makedirs(packageOutPath, exist_ok=True)

print("Building packages...")
filesToProcess = []
for (root, dirs, files) in os.walk(basePackagePath, topdown=False):
    relroot = os.path.relpath(root, basePackagePath)
    assert "../" not in relroot
    for f in files:
        f = os.path.join(relroot,f).replace("\\","/")
        if f.startswith("./"):
            f = f[2:]
        
        f = "/"+f
        print(f)
        filesToProcess.append(f)

class FileUpdateType(Enum):
    UpdateAndRestoreAlways = 0 # the default type
    UpdateIfUnchanged = 1
    OnlyInstallInitially = 2

    def to_bytes(self):
        assert self.value <= 255
        return int(self.value).to_bytes(1, BYTE_ORDER)

class PackageFile():
    def __init__(self, text:str):
        if ";" not in text:
            text = "UpdateAndRestoreAlways;"+text
        
        splitted = text.split(';')
        self.fileUpdateType = FileUpdateType[splitted[0]]
        self.path = splitted[1]

        # initted later
        self.contents:bytes = None 
        self.contentsHashSha256:str = None # hash is purely for determining whether the file has changed

    def __repr__(self):
        return f"[PackageFile: {self.path} {len(self.contents)} bytes]"

    def serialized(self) -> bytes:
        encodedPath:bytes =  self.path.encode("utf-8")
        encodedContents:bytes =  self.contents
        assert len(encodedPath) <= 4096 # https://askubuntu.com/questions/859945/what-is-the-maximum-length-of-a-file-path-in-ubuntu
        assert len(encodedContents) < 2**(8*4)
        return b''.join([self.fileUpdateType.to_bytes(), 
                         len(encodedPath).to_bytes(2, BYTE_ORDER), encodedPath,
                         len(encodedContents).to_bytes(4, BYTE_ORDER), encodedContents,                         
                         self.contentsHashSha256.encode("utf-8"),
                        ])

class ParsedPackageSourceEntry():
    def __init__(self, files, metadata):
        self.files: list[PackageFile] = files
        self.metadata: dict[str,any] = metadata

class ParsedPackageSource():    
    def __init__(self, text:str): # todo move file reading into a function to not do meaningful stuff in ctor
        currentPackage = None
        currentPackageMetadata = None
        currentPackageFiles = None
        parsedPackages: dict[str,ParsedPackageSourceEntry] = dict()

        def pushPackage():
            parsedPackages[currentPackage] = ParsedPackageSourceEntry(currentPackageFiles, currentPackageMetadata)

        for line in [l.strip() for l in text.splitlines()]:
            if len(line) == 0:
                continue
            
            assert line.startswith("#") or currentPackage is not None, ".package_source file must start with a package header line"

            if line.startswith("#"):
                line = line[1:].strip()
                if currentPackage is not None:
                    pushPackage()
                    currentPackage = None
                    currentPackageMetadata = None
                    currentPackageFiles = None
                currentPackage = line
                currentPackageFiles = []
                currentPackageMetadata = dict()
            elif ":" in line:
                # extra metadata fields
                assert len(currentPackageFiles) == 0, f"metadata fields must come before the list of files. Package name: '{currentPackage}'"
                splitted = line.split(':', 1)
                currentPackageMetadata[splitted[0].strip()] = splitted[1].strip()
            else:
                assert currentPackage is not None                
                currentPackageFiles.append(PackageFile(line))

        if len(currentPackageFiles) > 0:
            pushPackage()
            currentPackage = None
            currentPackageMetadata = None
            currentPackageFiles = None
        self.parsedPackages = parsedPackages

    def readFileContents(self):
        for packageName, packageEntry in self.parsedPackages.items():
            if packageName != "ignored":
                for pFile in packageEntry.files:
                    actualPath = basePackagePath + "/" + pFile.path.lstrip("/")
                    assert os.path.isfile(actualPath), f"somehow this file didnt exist '{actualPath}', built from '{basePackagePath}' and '{pFile.path}'"
                    with open(actualPath, "rb") as f:
                        pFile.contents = f.read(-1)
                        pFile.contentsHashSha256 = hashlib.sha256(pFile.contents).hexdigest()
            

class PackageToUpload():
    def __init__(self, name:str, version:str, packageEntry:ParsedPackageSourceEntry):
        def getAndRemoveMetadataOrDefault(key:str, defaultValue:any):
            assert defaultValue is not None
            md = packageEntry.metadata
            if key not in md:
                return defaultValue
            rv = md.get(key)
            md[key] = None
            return rv


        self.name = name.strip()
        self.version = version.strip()
        self.files = packageEntry.files
        self.requirements = getAndRemoveMetadataOrDefault("Requirements", "")
        # e.g. something like 'coreutils[1.0.0,2.0.0),(2.1.0,];misc[5.2.2,5.2.2]' separated by ; which are all applied conjunctively, i.e all must be satisfied. Spaces are ignored and removed.
        # if multiple ranges are given, one of the ranges must be satisfied; not implemented for now
        self.description = getAndRemoveMetadataOrDefault("Description", "")
        leftoverMetadataKeys = packageEntry.metadata.keys()
        if len(leftoverMetadataKeys) > 0 :
            AssertionError(f"Package '{self.name}' contained invalid metadata keys: {str(list(leftoverMetadataKeys))}")
    def __repr__(self):
        inner = ('s' if len(self.files) != 1 else "")
        return f"[PackageToUpload: {self.name}:{self.version}, {len(self.files)} file{inner}]"

    def getPackageHash(self) -> str:
        return hashlib.sha256(self.serialized()).hexdigest()
        #encodedName = self.name.encode("utf-8")
        #encodedVersionStr = self.version.encode("utf-8")
        #return hashlib.sha256(b''.join([encodedName, encodedVersionStr] + [f.contentsHashSha256 for f in self.files.sort(lambda x:x.path)])).digest()

    def serialized(self) -> bytes:
        encodedName = self.name.encode("utf-8")
        encodedVersionStr = self.version.encode("utf-8")
        encodedRequirementsStr = self.requirements.encode("utf-8")
        encodedDescriptionStr = self.description.encode("utf-8")
        fileCount = len(self.files)
        assert len(encodedName) < 2**16
        assert len(encodedVersionStr) < 2**16
        assert len(encodedRequirementsStr) < 2**16
        assert len(encodedDescriptionStr) < 2**16
        assert fileCount < 2**32
        rv = b''.join([len(encodedName).to_bytes(2, BYTE_ORDER), encodedName, 
                         len(encodedVersionStr).to_bytes(2, BYTE_ORDER), encodedVersionStr,
                         len(encodedRequirementsStr).to_bytes(2, BYTE_ORDER), encodedRequirementsStr,
                         len(encodedDescriptionStr).to_bytes(2, BYTE_ORDER), encodedDescriptionStr,
                         fileCount.to_bytes(4, BYTE_ORDER)])
        for f in self.files:
            serialized = f.serialized()            
            assert len(serialized) < 2**32
            rv = b''.join([rv, len(serialized).to_bytes(4, BYTE_ORDER), serialized])
        
        return rv            


packageSource = None
with open(os.path.join(basePackagePath,".package_source"), "r") as f:
    packageSource = ParsedPackageSource(f.read(-1))

packageSource.readFileContents()
filesToProcess.remove("/.package_source") # should always be present and we always need to remove it as we never want to package it

# make sure the ignored files exist, and remove them from filesToProcess
if packageSource.parsedPackages["ignored"] is not None:
    for ignoredFile in [p.path for p in packageSource.parsedPackages["ignored"].files]:
        if ignoredFile not in filesToProcess:
            raise AssertionError(f"ignored file {ignoredFile} was not found in the source folder")
        filesToProcess.remove(ignoredFile)

packagesToUpload:dict[str,PackageToUpload] = dict()
# create all packages, remove processed files from filesToProcess
for (packageName, packageEntry) in packageSource.parsedPackages.items():
    if packageName != "ignored":
        splitted = packageName.split(':')
        assert len(splitted) == 2
        currPackage = PackageToUpload(*splitted, packageEntry)
        for file in currPackage.files:
            if file.path not in filesToProcess:
                raise AssertionError(f"file '{file.path}' of package {packageName} was not found in the source folder")
            filesToProcess.remove(file.path)
            assert file.contents is not None # should be nonnull otherwise we somehow didnt read the file?
        
        assert currPackage.name not in packagesToUpload
        packagesToUpload[currPackage.name] = currPackage

if len(filesToProcess) > 0:    
    raise AssertionError("There are leftover files that are neither ignored nor belong to any package: "+str(list([f for f in filesToProcess])))

serializedPackages = dict([(f"{p.name}:{p.version}", p.serialized()) for p in packagesToUpload.values()])

# make http request to packages.ac.ghxx.dev/main/dev/packages.txt and make sure each package is either identical (content + version) or has its version number increased
print("Obtaining existing package list to ensure lack of duplicates...")
mainDevManifestResp = urlopen("https://packages.ac.ghxx.dev/main/dev/packages.txt")
assert mainDevManifestResp.code == 200
mainDevManifestRespLines: list[str] = mainDevManifestResp.read().decode("utf-8").splitlines()

# TODO parse manifest, make sure we havent built a package with the same version but different contents
class PackageListEntry:
    def __init__(self, entries:dict):
        self.Package = "???"
        def getAndRemoveOrDefault(key:str, default:str=None):
            if key not in entries:                
                assert default is not None, f"missing required key '{key} in package '{self.Package}'"
                return default.strip()
            rv = entries[key].strip()
            entries[key] = None
            return rv
        
        self.Package = getAndRemoveOrDefault("Package")
        self.PackageHash = getAndRemoveOrDefault("PackageHash")
        self.Description = getAndRemoveOrDefault("Description", "")

packageList:dict[str,PackageListEntry] = dict()
currentProperties:dict[str,str] = dict()
def buildPackageListEntry():
    assert "Package" in currentProperties
    entry = PackageListEntry(dict(currentProperties))
    assert entry.Package not in packageList
    packageList[entry.Package] = entry
    currentProperties.clear()


for line in mainDevManifestRespLines:
    if len(line.strip()) == 0:
        continue

    splitted = [s.strip() for s in line.split(":", 1)]
    if splitted[0] == "Package" and "Package" in currentProperties:
        buildPackageListEntry()
    assert splitted[0] not in currentProperties
    currentProperties[splitted[0]] = splitted[1]

if "Package" in currentProperties:
    buildPackageListEntry()

def linqSingle(collection:list[any], filter):
    rv = None
    for entry in collection:
        if filter(entry):
            assert rv is None
            rv = entry
    
    assert rv is not None
    return rv

def linqAny(collection:list[any], filter):
    for entry in collection:
        if filter(entry):
            return True
    return False

# TODO remove all files from packagesToUpload that are identical to the ones already in the manifest, and probably clear the packageOut folder
for (existingPackageNameAndVersion, existingPackage) in packageList.items():
    splitted = [s.strip() for s in existingPackageNameAndVersion.split(":", 1)]
    existingPackageName = splitted[0]
    existingPackageVersion = splitted[1]
    if existingPackageName in packagesToUpload: # no need to process packages that we arent modifying
        newPackageVersion = packagesToUpload[existingPackageName]        
        if newPackageVersion.version == existingPackageVersion: # if version is the same, the hash must be too, otherwise we forgot to bump the version
            assert newPackageVersion.getPackageHash() == existingPackage.PackageHash, f"Package hash for package \n>>>>>>>>>>   {existingPackageName}   <<<<<<<<<<\n differs but version is already in use in the online dev package list. Did you forget to bump the version number?"
            del packagesToUpload[existingPackageName] # dont upload it       
            print(f"Skipping package {existingPackageName} as it is already uploaded exactly as produced")                     
        else:
            # TODO grab all the versions in packageList for the current package and make sure the new one is higher probably?
            pass # upload it
        

print("Built packages are valid, writing output...")
for _,toUpload in packagesToUpload.items():
    with open(os.path.join(scriptPath, "packageOut", f"{toUpload.name}-{toUpload.version}.acpkg"), "wb") as f:
        f.write(toUpload.serialized())
        f.flush()

print(f"\nDone. Produced {len(packagesToUpload)} package(s).")