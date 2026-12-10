import os
from enum import Enum
import hashlib

BYTE_ORDER = "little"

# purpose:
# dig through all the packages on the server and rebuild the packages.txt index files

packageRootFolder = "/var/www/ac_packages/main"

class PackageHeaderInfo():
    def __init__(self, name, version, requirements, description, packageHash):
        self.name = name
        self.version = version
        self.requirements = requirements
        self.description = description
        self.packageHash = packageHash
        self.isLatestVersion = False # is set later
    
    @staticmethod
    def fromFile(b:bytes):
        currPos = 0
        def read64kStringFromBytes():
            nonlocal currPos
            stringLength = int.from_bytes(b[currPos:currPos+2], BYTE_ORDER)
            currPos+=2
            assert currPos+stringLength <= len(b)
            rv = b[currPos:currPos+stringLength].decode("utf-8")
            currPos += stringLength
            return rv
        
        name = read64kStringFromBytes()
        version = read64kStringFromBytes()
        requirements = read64kStringFromBytes()
        description = read64kStringFromBytes()
        packageHash = hashlib.sha256(b).hexdigest()
        return PackageHeaderInfo(name, version, requirements, description, packageHash)
    
    def asString(self):
        return f"""Package: {self.name}: {self.version}
IsLatestVersionInHere: {'true' if self.isLatestVersion else 'false'}
PackageHash: {self.packageHash}
Description: {self.description}
"""
    
def versionIsGreaterThanVersion(versionA:str, versionB:str):
    splittedA = versionA.split('.')
    splittedB = versionB.split('.')
    assert len(splittedA) == len(splittedB)
    for i in range(0, len(splittedA)):
        if splittedA[i] > splittedB[i]:
            return True
        
    return False


for branch in ["dev", "stable"]:
    print(f"========== Processing branch: {branch} ==========")
    branchRootFolder = os.path.normpath(os.path.join(packageRootFolder, branch))
    print(f"Branch root folder: {branchRootFolder}")
    os.makedirs(branchRootFolder, exist_ok=True)

    branchRootPackagesFolder = os.path.normpath(os.path.join(branchRootFolder, "packages"))
    print(f"Branch root packages subfolder: {branchRootPackagesFolder}")
    os.makedirs(branchRootPackagesFolder, exist_ok=True)

    textContent = ""
    foundPackages = []
    foundPackagesLargestVersion: dict[str,PackageHeaderInfo] = dict()
    for item in os.listdir(branchRootPackagesFolder):
        fullPath = os.path.normpath(os.path.join(branchRootPackagesFolder, item))
        if os.path.isfile(fullPath):
            print(f"Found package: {fullPath}")
            with open(fullPath, "rb") as f:
                pkg = PackageHeaderInfo.fromFile(f.read())
                assert item == f"{pkg.name}-{pkg.version}.acpkg"
                foundPackages.append(pkg)
                existingVersion = foundPackagesLargestVersion.get(pkg.name, None)
                if existingVersion is None or versionIsGreaterThanVersion(pkg.version, existingVersion.version):
                    if existingVersion is not None:
                        existingVersion.isLatestVersion = False
                    foundPackagesLargestVersion[pkg.name] = pkg
                    pkg.isLatestVersion = True


    for package in foundPackages:
        if len(textContent) > 0:
            textContent += "\n"   
        textContent += package.asString()

    print(f"""-------- Resulting content: --------
{textContent}------------------------------------""")

    # write the packages.txt file to disk using a different filename and then replace via move, such that we have atomic writes
    tempPackagesTxtFilePath = os.path.join(branchRootFolder, "packages.txt.temp")
    finalPackagesTxtFilePath = os.path.join(branchRootFolder, "packages.txt")
    with open(tempPackagesTxtFilePath, "w") as f:
        f.write(textContent)
        f.flush()
    
    os.replace(tempPackagesTxtFilePath, finalPackagesTxtFilePath)
    print(f"=================================================")

