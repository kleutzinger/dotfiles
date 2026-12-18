# The following lines were added by Docker Desktop to add commands to your PATH.
export PATH="$PATH:/Users/kevin/.docker/bin"
# End of Docker Desktop section.

set -gx GEM_HOME $HOME/.local/share/gem/ruby/3.0.0
set -gx SCRIPTS_DIR $HOME/scripts/
#xmodmap $HOME/.Xmodmap
set -gx NOTE_DIR $HOME/notes
set -gx EDITOR nvim
set -gx PAGER moor
set -gx MOAR '--statusbar=inverse --no-linenumbers'
set -gx MOZ_X11_EGL 1
set fish_greeting
set pipenv_fish_fancy yes
set -gx FZF_LEGACY_KEYBINDINGS 0 # set fzf https://github.com/jethrokuan/fzf#usage
set -gx DOKKU_HOST kevbot.xyz
# set -gx PYTHONBREAKPOINT pdb.set_trace
set -gx MYVIMRC $HOME/.config/nvim/init.vim
set -gx SXHKD_SHELL /usr/bin/sh
set -gx STEAM_COMPAT_DATA_PATH $HOME/.proton
set -gx FZF_DEFAULT_OPTS '--height 75% --layout=reverse --border'


if string match -q "*XFCE*" $XDG_CURRENT_DESKTOP; or string match -q "*xfce*" $DESKTOP_SESSION
  set -gx GDK_SCALE 1
  set -gx QT_AUTO_SCREEN_SCALE_FACTOR 1
  set -gx QT_SCALE_FACTOR 2
end

alias bunx="bun x"
set -gx BROWSER "python3 -m webbrowser"

if test -e $HOME/.config/fish/secrets.fish
    source $HOME/.config/fish/secrets.fish
end

# https://github.com/decors/fish-colored-man settings
set -g man_blink -o red
set -g man_bold -o green
set -g man_standout -b white 586e75
set -g man_underline -u 93a1a1

complete --command indent_function --arguments '(functions)'
complete -c ytpp -w youtube-dl
complete -c yay -w yay
# complete -c yadm -w git
complete -c yadm -e

function fed
    $EDITOR ~/.config/fish/config.fish
    $EDITOR ~/.config/fish/abbrs.fish
    exec fish
end

function ved
    pushd ~/.config/nvim
    GIT_DIR=~/.local/share/yadm/repo.git GIT_WORK_TREE=~ $EDITOR ./
    popd
end

function yedit --description "edit with yadm as git dir"
    # if no args, search for  a file with yadm ls-files
    if count $argv >/dev/null
        set FILE $argv
    else
        set FILE (yadm ls-files | fzf)
        if test -z $FILE
            echo "No file selected"
            return 1
        end
    end
    set FILE "$HOME/$FILE"
    GIT_DIR=~/.local/share/yadm/repo.git GIT_WORK_TREE=~ $EDITOR $FILE
    # if file exitst, add
    if test -e $FILE
        yadm add $FILE
    end
end

function e -d "open a file in a text editor"
    $EDITOR $argv
end
function fish_user_key_bindings
    bind ctrl-h backward-kill-path-component
end

function rr
    set PREV_CMD (history | head -1)
    set PREV_OUTPUT (eval $PREV_CMD)
    set CMD $argv[1]
    echo "Running '$CMD $PREV_OUTPUT'"
    eval "$CMD $PREV_OUTPUT"
end

function read_confirm
    while true
        read -l -P 'Do you want to continue? [y/N] ' confirm

        switch $confirm
            case Y y
                return 0
            case '' N n
                return 1
        end
    end
end

function cdg --description "cd to root of git project"
    cd (git rev-parse --show-toplevel)
end

# https://github.com/fish-shell/fish-shell/issues/7485#issuecomment-728984689
set -l xdg_data_home $XDG_DATA_HOME ~/.local/share
set -gx --path XDG_DATA_DIRS $xdg_data_home[1]/flatpak/exports/share:/var/lib/flatpak/exports/share:/usr/local/share:/usr/share


set --export XDG_CONFIG_HOME "$HOME/.config"

for flatpakdir in ~/.local/share/flatpak/exports/bin /var/lib/flatpak/exports/bin
    if test -d $flatpakdir
        contains $flatpakdir $PATH; or set -a PATH $flatpakdir
    end
end

function bh -d "bat history"
    bat ~/.local/share/fish/fish_history
end

if type -q zoxide
    zoxide init fish | source
end

if type -q starship
    starship init fish | source
end

fish_add_path -g $PATH $HOME/.local/bin $SCRIPTS_DIR $PATH $GEM_HOME/bin $HOME/.yarn/bin/ $HOME/.deno/bin $HOME/.npm/bin/ $HOME.cargo/bin
# readability
fish_add_path -g $HOME/.cargo/bin $HOME/.bin $HOME/go/bin $HOME/.virtualenvs/++gits+ebcli/bin $SCRIPTS_DIR/music-history

# bun on ubuntu
if test (uname -n) = kevbot.xyz
    set --export BUN_INSTALL "$HOME/.bun"
    set --export PATH $BUN_INSTALL/bin $PATH
else if test (uname -s) = Linux
    # this is for rootless docker
    set -gx DOCKER_HOST unix://$XDG_RUNTIME_DIR/docker.sock
    set -gx PATH $HOME/.bun/bin $PATH
else if test (uname -s) = Darwin  # MacOS
  set -g PATH /opt/homebrew/opt/ffmpeg-full/bin \
        (string match -v "/opt/homebrew/opt/ffmpeg-full/bin" $PATH)
  # add go bin dir as path, too
  set -g PATH $HOME/go/bin $PATH
  # default Claude Code to Opus on work computer
  set -gx ANTHROPIC_MODEL claude-opus-5-5
end

if status is-interactive
    if type -q atuin
        atuin init fish --disable-up-arrow | source
        # atuin dropped shell env var export in v18.23.0; re-export legacy synced vars ourselves
        atuin_load_dotfiles_vars
    end
end

if test -e /usr/share/doc/find-the-command/ftc.fish
    source /usr/share/doc/find-the-command/ftc.fish noprompt noupdate
end

if test -e ~/.iterm2_shell_integration.fish
    source ~/.iterm2_shell_integration.fish
end

function check_yadm --description 'check yadm for changes'
    if type -q yadm
        set -l YADM_CHECK_FILE /tmp/yadm_check_time
        set -l YADM_CHECK_TIME (cat $YADM_CHECK_FILE 2>/dev/null)
        set -l YADM_CHECK_INTERVAL (math '60 * 60 * 24') # 24 hours

        if test (math "$YADM_CHECK_TIME + $YADM_CHECK_INTERVAL") -lt (date +%s)
            echo "Checking yadm status..."
            yadm pull
            echo 'pulled...'
            yadm status
            date +%s >$YADM_CHECK_FILE
        end
    end
end

source ~/.config/fish/abbrs.fish

if type -q kubectl
  kubectl completion fish | source
end

if status is-interactive
  check_yadm
end

if type -q mise
    mise activate fish | source
end


# Added by LM Studio CLI (lms)
set -gx PATH $PATH /Users/kevin/.lmstudio/bin
# End of LM Studio CLI section

