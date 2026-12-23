#!/bin/bash
cp -r /base /work && chmod -R u+w /work && cd /work
for i in 1 2; do s=$(date +%s)
python3 -I templates/package/checks/verify_skill.py > /out/verify$i.log 2>&1; echo "run $i exit $? in $(( $(date +%s) - s ))s" >> /out/verify.exit
cp SKILL_VERIFY.json /out/SKILL_VERIFY$i.json; done
python3 -I templates/package/checks/fixtures/run_fixtures.py > /out/fixtures.log 2>&1; echo "fixtures exit $?" >> /out/verify.exit
python3 -I templates/package/checks/verify_spec_coverage.py --strict > /out/coverage.log 2>&1; echo "coverage exit $?" >> /out/verify.exit
