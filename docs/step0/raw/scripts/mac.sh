cd $S/mac/new; s=$(date +%s); python3 -I templates/package/checks/verify_skill.py > $S/out/mac/new.log 2>&1; echo "exit $? in $(( $(date +%s) - s ))s" > $S/out/mac/new.exit
