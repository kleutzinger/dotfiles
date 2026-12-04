# Only allow launching claude inside herdr-app (herdr panes report TERM_PROGRAM=ghostty).
# Bypass in a pinch with: command claude
function claude --description 'Run claude only inside herdr-app'
    if test "$TERM_PROGRAM" != ghostty
        echo "claude: not running inside herdr-app. Launch it from herdr-app instead (bypass: command claude)." >&2
        return 1
    end
    command claude $argv
end
