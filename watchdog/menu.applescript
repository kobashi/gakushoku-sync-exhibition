-- Standard Additions only. No GUI scripting, shell interpolation or elevated access.
on run argv
    set actionName to item 1 of argv
    set promptText to item 2 of argv
    set caption to "学食展示　番犬の設定"
    try
        if actionName is "choose" then
            set optionsList to items 3 thru -1 of argv
            set picked to choose from list optionsList with title caption with prompt promptText OK button name "選択" cancel button name "閉じる"
            if picked is false then return ""
            repeat with i from 1 to count of optionsList
                if item i of optionsList is item 1 of picked then return i as text
            end repeat
        else if actionName is "input" then
            set answer to display dialog promptText default answer (item 3 of argv) with title caption buttons {"キャンセル", "次へ"} default button 2 cancel button 1
            return text returned of answer
        else if actionName is "confirm" then
            display dialog promptText with title caption buttons {"キャンセル", item 3 of argv} default button 1 cancel button 1
            return "yes"
        else
            display dialog promptText with title caption buttons {"閉じる"} default button 1
            return "ok"
        end if
    on error number -128
        return ""
    end try
end run
