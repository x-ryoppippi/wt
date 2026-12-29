
if not functions -q __wt_previous_git
    if functions -q git
        functions -c git __wt_previous_git
    else
        function __wt_previous_git
            command git $argv
        end
    end
end

function git --wraps git
    switch "$argv[1]"
        case wt
            wt $argv[2..]
        case wtpr
            wt pr $argv[2..]
        case '*'
            __wt_previous_git $argv
    end
end

complete -c git -n __fish_use_subcommand -a wt -d 'Open a worktree'
complete -c git -n __fish_use_subcommand -a wtpr -d 'Open a pull request worktree'
complete -c git -n '__fish_seen_subcommand_from wt' -f -a '(__wt_targets)'
