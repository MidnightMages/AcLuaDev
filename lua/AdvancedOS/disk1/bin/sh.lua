local kernel = require("kernel")
local fs = require("filesystem")
local argString = kernel:getCurrentProcess().args
local function printPrefix()
    local path = kernel:getCurrentWorkingDirectory()
    assert(#path>0, "cwd was empty?")
    if path:sub(1,1) ~= "/" then
        path = "/"..path
    end
    printInline("\rroot@hostname:"..tostring(path).."# ")
end

kernel:debug("Shell with PID", kernel:getCurrentProcess().pid, "was started")

---@type string[]
local history = nil -- todo history file maybe; or at least add commands to history
local historyPtr = 0
local MAX_HISTORY_LINE_COUNT<const> = 50

local historyFilePath = "/root/.history"
local function tryLoadHistoryFile()
    if history ~= nil then return end -- already loaded, so nothing to do
    if not fs:fileExists(historyFilePath) then fs:writeAllText(historyFilePath, "") end -- create history file if necessary
    history = {}
    for line in (fs:readAllText(historyFilePath)):gmatch("[^\r\n]+") do
        if string.trim(line) ~= "" then
            table.insert(history, line)
        end
    end
end

local function saveHistoryFile()
    while #history > MAX_HISTORY_LINE_COUNT do table.remove(history, 1) end
    fs:writeAllText(historyFilePath, table.concat(history, "\n"))
end

local function executeStatement(statement)
    if statement == "exit" then
        return true
    end
    local splitted = string.split(statement, " ")
    local executablePath = splitted[1]
    local argString = #splitted > 0 and table.move(splitted, 2, #splitted, 1, {}) or {}

    if executablePath == "cd" then
        local path = table.concat(argString, " ")
        if #path == 0 then
            print("ERROR: cd requires an argument being the path to cd to.")
            return
        end
        local firstChar = path:sub(1,1)
        if firstChar ~= "~" and firstChar ~= "/" then -- if relative
            path = kernel:getCurrentWorkingDirectory()..path
        end
        path = kernel:normalizePath(path)
        if not fs:directoryExists(path) then
            print("ERROR: cannot cd to directory "..tostring(path).. " as it does not exist.")
            return
        end
        kernel:setCurrentWorkingDirectory(path)
    else
        local dstPath = "/bin/"..executablePath..".lua"
        if fs:fileExists(dstPath) then           
            local proc = kernel:startProcessFromPath(dstPath, argString)
            local wasSuccess = kernel:waitForProcessExit(proc)

            kernel:debug("result:", wasSuccess and "success" or "error") 
        else
            print("ERROR: file '"..tostring(dstPath).."' does not exist")
        end
    end
end

if (argString or "") ~= "" then
    executeStatement(argString)
    return 0
end

local rcFile = "/root/.bongorc"
if fs:fileExists(rcFile) then
    local rcFileContents = fs:readAllText(rcFile)
    executeStatement(rcFileContents)
end

local captureInput = true
local stringBuffer = ""
local function charTyped(key) -- return whether to exit
    if not captureInput then return end
    if key == "\b" then
        if #stringBuffer > 0 then
            printInline(key)
            stringBuffer = stringBuffer:sub(1, #stringBuffer - 1)
        end
    else
        printInline(key)
    end

    if key == "\n" then
        local statement = stringBuffer
        stringBuffer = ""
        captureInput = false
        historyPtr = 0
        if string.trim(statement) ~= "" then -- we will write to history file or at least have to load it
            tryLoadHistoryFile() -- load it if we havent already            
            if #history == 0 or history[#history] ~= statement then -- only append history line if it is not the same as the most recent history line as thats a bit pointless
                table.insert(history, statement)
                saveHistoryFile()
            end
        end
        local res = executeStatement(statement)
        captureInput = true
        if res == true then
            return true
        end
        printPrefix()
    elseif key ~= "\b" then
        stringBuffer = stringBuffer .. key
    end
end

local function loadAndShowHistoryLine()
    local historyLine = historyPtr == 0 and "" or history[#history-(historyPtr-1)]
    printInline(string.rep("\b", math.max(0,#stringBuffer - #historyLine)))
    printPrefix()
    printInline(historyLine)
    stringBuffer = historyLine
end

printInline("-----------\n")
printInline("Bongo Shell\n")

printPrefix()

local keepRunning = true
kernel:registerEventCallback("charTyped", function(...)
    if charTyped(select(2,...)) then keepRunning = false end
end)

local KC_UPARROW = 265
local KC_DOWNARROW = 264
local KC_LEFTARROW = 263
local KC_RIGHTARROW = 262

kernel:registerEventCallback("keyPressed", function(...)
    local _, _, keyCode, _, modifiers = ...
    if modifiers == 0 then
        if keyCode == KC_UPARROW then
            tryLoadHistoryFile()
            if historyPtr < #history then
                historyPtr = historyPtr + 1
                loadAndShowHistoryLine()
            end
        elseif keyCode == KC_DOWNARROW then
            if historyPtr >= 1 then
                historyPtr = historyPtr - 1
                loadAndShowHistoryLine()
            end
        end
    end
end)
while keepRunning do
    sleep(1);
end