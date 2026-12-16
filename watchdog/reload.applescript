on run argv
    set expectedURL to item 1 of argv
    if application "Google Chrome" is not running then error "Chrome is closed"
    with timeout of 8 seconds
        tell application "Google Chrome"
            repeat with win in windows
                repeat with t in tabs of win
                    if (URL of t as text) is expectedURL then
                        reload t
                        return
                    end if
                end repeat
            end repeat
        end tell
    end timeout
    error "Exhibition tab not found"
end run
