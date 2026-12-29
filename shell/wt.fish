function wt --description 'Open a Git worktree'
    if status is-command-substitution; or contains -- --nocd $argv; or contains -- --json $argv
        command wt $argv
        return $status
    end

    for word in $argv
        switch $word
            case --relative
                continue
            case list ls path current help --help -h -v --version --init plan tidy remove -d --delete manage unmanage protect unprotect clone-ignored poi
                command wt $argv
                return $status
        end
        break
    end

    set -l lines (command wt $argv)
    set -l code $status
    if test $code -eq 0; and test (count $lines) -eq 1; and string match -q '/*' -- "$lines[1]"
        cd -- "$lines[1]"
        return $status
    end
    if test (count $lines) -gt 0
        printf '%s\n' $lines
    end
    return $code
end

function __wt_targets
    command git for-each-ref '--format=%(refname:strip=2)' refs/heads 2>/dev/null
    command git worktree list --porcelain 2>/dev/null | string replace -rf '^worktree ' ''
end

complete -c wt -f
complete -c wt -n __fish_use_subcommand -a 'list current path add pr manage unmanage protect unprotect plan remove clone-ignored poi'
complete -c wt -n 'not __fish_seen_subcommand_from pr poi list current' -a '(__wt_targets)'
complete -c wt -l nocd -d 'Print the worktree path'
complete -c wt -l json -d 'Print JSON'
complete -c wt -l relative -d 'Keep the current subdirectory'
complete -c wt -l basedir -r -F -d 'Set the worktree base directory'
complete -c wt -s b -l branch -r -d 'Choose a local branch'
