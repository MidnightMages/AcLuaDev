local internet = assert(components:getFirst("internet"), "failed to get internet component")
assert(internet.isHttpEnabled, "apm requires internet access, but http is disabled serverwide")
assert(internet.isConnectedToWan, "apm requires internet access, but this computer does not seem to be connected to a WAN router")
local fs = require("filesystem")

local apmDataDir = "/etc/apm"

---@class ApmPackage
---@field name string
---@field version string
local package = {}


local function parsePackageList(packageListText)
    local currentProperties = {}

    ---@type ApmPackage[]
    local builtPackages = {}
    local function checkPopPackage()
        if next(currentProperties) then
            local nameAndVersion = string.split(assert(currentProperties["Package"]), ":")
            local packageName = string.trim(nameAndVersion[1])
            local packageVersion = string.trim(nameAndVersion[2])

            ---@type ApmPackage
            local newPackage = {
                name = packageName,
                version = packageVersion,
            }
            table.insert(builtPackages, newPackage)

            currentProperties = {}
        end
    end

    for line in string.gmatch(packageListText, "[^\r\n]+") do
        line = string.trim(line)
        if #line > 0 then -- ignore empty lines
            local splitted = string.split(line, ":", 2)
            for i = 1, #splitted do splitted[i] = string.trim(splitted[i]) end -- trim key and value
            local key = splitted[1]; local value = splitted[2];
            if key == "Package" then -- might be the start of a new package, which means we need to reset currentProperties and build a package from it
                checkPopPackage()
            end

            assert(not currentProperties[key], ("key %s already exists in package??"):format(key))
            currentProperties[key] = value
        end
    end
    checkPopPackage() -- pop the final one

    return builtPackages
end

local function getAndParseOnlinePackageList()
    local resp = internet:sendHttpRequest("https://packages.ac.ghxx.dev/main/dev/packages.txt", "GET")
    assert(resp:getStatusCode()//100 == 2, "non 2xx status code when trying to grab package list :(")    
    return parsePackageList(resp:getResponseBody())
end

local function getAndParseCurrentlyInstalledPackageList()
    if not fs:directoryExists(apmDataDir) then
        fs:makeDirectory(apmDataDir)
    end
    
    local installedPackagesListPath = apmDataDir.."/installed.txt"
    if not fs:fileExists(installedPackagesListPath) then fs:writeAllText(installedPackagesListPath, "") end
    local installedPackageContent = fs:readAllText(installedPackagesListPath)
    return parsePackageList(installedPackageContent)
end

local allAvailablePackages = getAndParseOnlinePackageList()
for _,pkg in ipairs(allAvailablePackages) do
    print(pkg.name ..": "..pkg.version)
end

local currentlyInstalledPackages = getAndParseCurrentlyInstalledPackageList()

local function update() -- like apt update + apt upgrade
    -- get the list of currently wanted packages that are already installed (excluding dependencies)
    -- grab the online package list
    -- set ToUpdate = {}
    -- for each locally wanted package:
        -- get the current latest package version in the package list for the current package. If this version differs from what we have, add it to "ToUpdate"

    -- run install(ToUpdate), or maybe factor out a common body
end

---comment
---@param wantedPackages string[]
local function install(wantedPackages) -- like apt update + apt install
    -- grab the online package list
    -- get the list of currently wanted packages that are already installed (excluding dependencies)
    -- to this list, add 'wantedPackages', then add the dependencies of all packages
    -- from this extract the packages that need to be newly installed (i.e the ones wanted, and not installed already, or with an unsatisfactory version)

    -- download all the acpkg files that we need
    
    -- during each operation ensure the dependencies are installed; so begin with the leaf nodes (dependencies), and work our way up to the requested packages, 
    -- but still check each time to be sure.

    -- for each package:
        -- if this is an upgrade, remove all regular files or UpdateIfUnchanged if they are unchanged. Throw an error if an unknown file-flag is used.
        -- if this is an upgrade or newly installed, create all the files listed in the acpkg file and possibly in the future run the post-install lua script
end

local function remove() -- like apt remove
    -- assert that it is installed
    -- delete all files listed in the package info; probably also delete configuration files. Also delete modified files.    
end

-- for the initial setup, tell apm which package versions are already installed on the system, and just install those ones again, while ignoring that the destination files already exist.
-- though, cleaner would be to just generate the metadata and maybe omit some filehashes or some info thats not absolutely necessary