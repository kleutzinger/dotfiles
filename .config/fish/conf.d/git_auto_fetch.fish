function __git_auto_fetch_check --description "Fetch periodically and report commits missing from HEAD"
    status is-interactive; or return
    type -q git; or return

    set -l previous_git_dir
    if set -q __git_auto_fetch_current_git_dir
        set previous_git_dir "$__git_auto_fetch_current_git_dir"
    end
    set -g __git_auto_fetch_current_git_dir

    set -l git_info (command git rev-parse --is-inside-work-tree --absolute-git-dir --git-common-dir 2>/dev/null)
    or return
    test "$git_info[1]" = true; or return
    set -l git_dir "$git_info[2]"
    # Worktrees share refs, so they share one fetch stamp via the common dir.
    set -l common_dir (path resolve -- "$git_info[3]")
    set -l entered_repo 0
    if test "$previous_git_dir" != "$git_dir"
        set entered_repo 1
    end
    set -g __git_auto_fetch_current_git_dir "$git_dir"

    set -l upstream (command git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)
    or return

    set -l cache_home "$HOME/.cache"
    if set -q XDG_CACHE_HOME; and test -n "$XDG_CACHE_HOME"
        set cache_home "$XDG_CACHE_HOME"
    end

    set -l cache_dir "$cache_home/fish/git-auto-fetch"
    set -l cache_key (string replace -a '/' '%' -- "$git_dir")
    set -l fetch_stamp "$cache_dir/"(string replace -a '/' '%' -- "$common_dir")".fetch"
    set -l behind_state "$cache_dir/$cache_key.behind"
    set -l now (date +%s)
    set -l last_fetch 0

    if test -f "$fetch_stamp"
        set last_fetch (string trim <"$fetch_stamp")
        string match -qr '^[0-9]+$' -- "$last_fetch"; or set last_fetch 0
    end

    # Stamp before fetching so rapid directory changes cannot start duplicate jobs.
    if test (math "$now - $last_fetch") -ge 600
        command mkdir -p "$cache_dir"; or return
        printf '%s\n' "$now" >"$fetch_stamp"; or return
        # Never prompt: no HTTPS credential prompt, and ssh in batch mode unless
        # the user already configured an ssh command.
        set -l ssh_env
        if not set -q GIT_SSH_COMMAND; and not command git config --get core.sshCommand >/dev/null 2>&1
            set ssh_env "GIT_SSH_COMMAND=ssh -o BatchMode=yes -o ConnectTimeout=5"
        end
        env GIT_TERMINAL_PROMPT=0 $ssh_env git fetch --quiet --prune --no-write-fetch-head </dev/null >/dev/null 2>&1 &
        set -l fetch_pid $last_pid
        disown $fetch_pid
        set -g __git_auto_fetch_pid $fetch_pid
        # On repo entry, give the fetch up to ~2s so the notice shows immediately.
        if test "$entered_repo" = 1
            for i in (seq 20)
                kill -0 $fetch_pid 2>/dev/null; or break
                sleep 0.1
            end
        end
    end

    set -l behind (command git rev-list --count "HEAD..$upstream" 2>/dev/null)
    or return
    string match -qr '^[0-9]+$' -- "$behind"; or return

    set -l previous_behind
    if test -f "$behind_state"
        set previous_behind (string trim <"$behind_state")
    end

    if test "$behind" = 0
        command rm -f "$behind_state"
    else if test "$entered_repo" = 1; or test "$behind" != "$previous_behind"
        set -l noun commits
        test "$behind" = 1; and set noun commit
        printf 'git: behind %s by %s %s; run: git pull --ff-only\n' "$upstream" "$behind" "$noun"
        command mkdir -p "$cache_dir"; or return
        printf '%s\n' "$behind" >"$behind_state"
    end
end

function __git_auto_fetch_preexec --on-event fish_preexec
    set -g __git_auto_fetch_in_command 1

    # A git command run while the background fetch is still updating refs can
    # fail with "cannot lock ref". Let the fetch finish first (up to ~10s).
    set -q __git_auto_fetch_pid; or return
    set -l pid $__git_auto_fetch_pid
    string match -qr '(^|[;&|(\s])git(\s|$)' -- "$argv[1]"; or return
    if not kill -0 $pid 2>/dev/null; or test (command ps -p $pid -o comm= 2>/dev/null | path basename) != git
        set -e __git_auto_fetch_pid
        return
    end
    printf 'git: waiting for background fetch...\n' >&2
    for i in (seq 100)
        kill -0 $pid 2>/dev/null; or break
        sleep 0.1
    end
    set -e __git_auto_fetch_pid
end

# Covers directory changes outside a command (key bindings, prevd/nextd widgets);
# during a command, postexec runs the check once the command finishes.
function __git_auto_fetch_on_cd --on-variable PWD --description "Check Git remote after changing directories"
    set -q __git_auto_fetch_in_command; and return
    __git_auto_fetch_check
end

function __git_auto_fetch_postexec --on-event fish_postexec --description "Check Git remote after interactive commands"
    set -e __git_auto_fetch_in_command
    __git_auto_fetch_check
end
