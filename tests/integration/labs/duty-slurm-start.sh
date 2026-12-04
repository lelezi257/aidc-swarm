#!/bin/sh
set -eu
state=/var/lib/slurm
node=$(hostname)
install -d -o munge -g munge /run/munge
install -d -o slurm -g slurm "$state/slurmctld"
install -d "$state/slurmd" /sys/fs/cgroup/system.slice
if [ ! -s /etc/munge/munge.key ]; then
    head -c 1024 /dev/urandom >/etc/munge/munge.key
fi
chown munge:munge /etc/munge/munge.key
chmod 400 /etc/munge/munge.key
su -s /bin/sh munge -c 'munged --force'
cat >/etc/slurm/slurm.conf <<EOF
ClusterName=aidc-duty-lab
SlurmctldHost=$node
SlurmUser=slurm
SlurmdUser=root
StateSaveLocation=$state/slurmctld
SlurmdSpoolDir=$state/slurmd
AuthType=auth/munge
AuthInfo=cred_expire=8
SwitchType=switch/none
ProctrackType=proctrack/pgid
TaskPlugin=task/none
SelectType=select/cons_tres
SlurmdParameters=config_overrides
SchedulerParameters=sched_interval=3
ReturnToService=2
NodeName=$node CPUs=1 RealMemory=128 State=UNKNOWN
PartitionName=lab Nodes=ALL Default=YES MaxTime=INFINITE State=UP
EOF
printf 'CgroupPlugin=cgroup/v2\nIgnoreSystemd=yes\nIgnoreSystemdOnFailure=yes\n' >/etc/slurm/cgroup.conf
slurmctld
slurmd
printf '#!/bin/sh\nexec python /lab/train.py\n' >/lab/run.sh
chmod 755 /lab/run.sh
exec sleep infinity
