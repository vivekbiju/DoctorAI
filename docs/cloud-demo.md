# AWS deployment — private synthetic portfolio demo

[Back to README](../README.md)

**Status:** private AWS smoke deployment verified on 29 December 2026 using the stack, Docker build, authenticated SSM tunnel and offline synthetic evaluation. The cloud preparation CI also passed. This is an ephemeral, single-operator research demo: no real patient information, no public medical service, no production claims.

## Architecture and scope

```mermaid
flowchart LR
    B["Your browser: 127.0.0.1:8002"] --> L["Local Session Manager plugin"]
    L -->|"Authenticated encrypted tunnel"| S["AWS Systems Manager"]
    S --> E["EC2 / SSM agent (London)"]
    E -->|"Host loopback: 8000"| D["Non-root DoctorAI container"]
    D --> V[("SQLite named volume / encrypted EBS")]
    D --> W["LangGraph / deterministic selector"]
```

The CloudFormation stack creates a dedicated VPC, subnet, internet gateway, route, zero-ingress security group, EC2 instance profile with the AWS-managed SSM core policy, and one x86_64 Amazon Linux 2023 t3.small instance with 20 GiB encrypted gp3 root storage, IMDSv2 required, and standard CPU credits. The public IPv4 address is for outbound HTTPS connectivity only; no incoming SSH, HTTP, HTTPS or database rule exists. There is no NAT gateway, load balancer, RDS, DNS name or public URL.

The container uses the existing image and application authentication, explicit offline mode, no provider keys, a new SQLite volume, loopback-only binding, read-only root filesystem, no Linux capabilities, memory/CPU/process limits and bounded Docker logs. The local PostgreSQL/Gemini workspace is untouched. The browser uses local HTTP inside an encrypted SSM tunnel (not public HTTPS). No application changes weaken trusted host or CSRF checks. Port-forwarded traffic content is not logged by Session Manager; AWS identity/session events are distinct from app review history. Do not treat this as a production security assessment.

## 1. Before spending anything

- Use an AWS account you control, with MFA and an authorized administrative deployment identity (prefer short-lived credentials; never create root access keys).
- Install [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) and the [Session Manager plugin for Windows](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-windows.html).
- Confirm the correct account and region. The examples use London (`eu-west-2`).
- Review the [AWS Pricing Calculator](https://calculator.aws/): EC2 t3.small compute, 20 GiB gp3 EBS, one public IPv4, data transfer, any optional logging and taxes. Credits/free-tier eligibility depend on the account; **not guaranteed free**. EBS continues billing while an instance is stopped.
- Set a small personal budget and email alerts in [AWS Billing and Cost Management](https://console.aws.amazon.com/cost-management/). Alerts are delayed notifications, not a hard spending cap. Plan one short demo session, then delete the stack.
- Do not copy the local database, .env, backups, credentials or real patient material to AWS.

In the Windows project directory (PowerShell), authenticate the CLI with your authorized identity. With AWS's project-based sign-up experience, choose the intended project via Builder ID and confirm the account ID privately against AWS Settings → Project → Additional info. The verified demo used a temporary assumed-role session, not the root user or permanent access keys. If Chrome has your project session but CLI opens another browser, copy the local sign-in URL to Chrome without sharing it. Keep the named profile separate from other AWS accounts.

```powershell
git pull origin main
aws --version
session-manager-plugin
aws login --profile doctorai-project --region eu-west-2
$env:AWS_PROFILE = 'doctorai-project'
aws sts get-caller-identity
aws cloudformation validate-template --region eu-west-2 --template-body file://deploy/aws/template.json
```

The last command checks template structure, not actual deployability or cost. The account identifier need not be shared. Keep the same verified profile for every command in this guide (set AWS_PROFILE again in a new terminal, or explicitly append --profile doctorai-project).

## 2. Create the sandbox (billable; only after approval)

Run from the repository root:

```powershell
aws cloudformation deploy --region eu-west-2 --stack-name doctorai-demo --template-file deploy/aws/template.json --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset
```

Wait for stack creation to finish, then retrieve the instance ID:

```powershell
$instance = aws cloudformation describe-stacks --region eu-west-2 --stack-name doctorai-demo --query "Stacks[0].Outputs[?OutputKey=='InstanceId'].OutputValue | [0]" --output text
$instance
aws ssm describe-instance-information --region eu-west-2 --filters "Key=InstanceIds,Values=$instance" --query "InstanceInformationList[0].PingStatus" --output text
```

Wait until PingStatus is Online. The stack completion does not prove the instance bootstrap succeeded. If it fails, inspect stack events and SSM status; do not add an inbound SSH rule. If the deployment fails, delete the failed stack after checking events.

## 3. Start the app (EC2 shell)

Open a shell through Systems Manager:

```powershell
aws ssm start-session --region eu-west-2 --target $instance
```

The prompt is now Linux on EC2, not your Windows PC. Run:

```bash
sudo cloud-init status --wait
sudo systemctl is-active docker
cd /tmp
git clone https://github.com/vivekbiju/DoctorAI.git doctorai-cloud
cd doctorai-cloud
git rev-parse HEAD
sudo bash deploy/aws/start-demo.sh
sudo docker exec -it doctorai-cloud-demo python -m app.accounts create demo-admin --role admin
```

Choose a unique 15+ character passphrase at the masked prompt; never paste it into chat, shell history or Git. Do not reuse your Windows account passphrase. If git clone reports the directory exists, inspect the previous checkout rather than overwriting it. If bootstrap failed, inspect `sudo tail -n 100 /var/log/cloud-init-output.log`; no credentials are passed by the template. If Docker health fails, run `sudo docker logs --tail 100 doctorai-cloud-demo`.

Verify the service before exiting the remote shell:

```bash
curl --fail http://127.0.0.1:8000/health
sudo docker port doctorai-cloud-demo
exit
```

Expect demo mode, LangGraph, SQLite, clinical_use false, and 127.0.0.1:8000 only.

## 4. Open the secure tunnel (Windows)

From the original PowerShell:

```powershell
aws ssm start-session --region eu-west-2 --target $instance --document-name AWS-StartPortForwardingSession --parameters "portNumber=8000,localPortNumber=8002"
```

Keep the terminal open. Open **http://127.0.0.1:8002** in a separate browser profile (cookies for local DoctorAI instances can collide across ports). Sign in as demo-admin. Create a fictional case, generate a draft, record simulated review, run all 50 offline scenarios, and inspect Observability. No provider credits are needed. Do not enable live providers in this profile. If the plugin is missing or the local port is in use, resolve that locally rather than opening firewall ports. A reusable helper is available as `deploy/aws/tunnel.ps1` if local PowerShell execution policy permits scripts.

## 5. Stop or destroy

Ctrl+C stops only the tunnel, not the instance. For a short break you can stop the EC2 instance, but its disk still incurs storage costs.

From Windows PowerShell, after confirming the account profile and retrieving the instance ID using section 2:

```powershell
aws ec2 stop-instances --region eu-west-2 --instance-ids $instance
aws ec2 wait instance-stopped --region eu-west-2 --instance-ids $instance
```

To resume a later demonstration:

```powershell
aws ec2 start-instances --region eu-west-2 --instance-ids $instance
aws ec2 wait instance-running --region eu-west-2 --instance-ids $instance
```

Wait for SSM Online and verify container health before reconnecting the tunnel. Restart/persistence across actual EC2 stop/start is not yet independently verified. The Docker container restarts on instance boot unless explicitly stopped. To end the demo and remove its resources, first close the tunnel. **Stack deletion terminates EC2 and deletes the encrypted root disk and all synthetic demo accounts/data on it. It does not touch your Windows project.** Do not store anything you need there.

```powershell
aws cloudformation delete-stack --region eu-west-2 --stack-name doctorai-demo
aws cloudformation wait stack-delete-complete --region eu-west-2 --stack-name doctorai-demo
```

Confirm stack status in CloudFormation, check that EC2 instance and volume are gone, and review Billing later for delayed charges. The template does not create standalone snapshots or retained disks.

## Verification and future work

`AWS demo preparation` GitHub Actions runs static infrastructure checks and the actual Docker launch script, exercises the authenticated offline workflow, and recreates the container to verify volume persistence. This uses GitHub runners, not AWS. [The first cloud-demo CI run passed](https://github.com/vivekbiju/DoctorAI/actions/runs/52369493590). The [standard CI run also passed](https://github.com/vivekbiju/DoctorAI/actions/runs/52369493899).

### Observed live infrastructure smoke session (29 December 2026)

User-observed terminal and browser screenshots confirmed CloudFormation stack success, managed-instance status Online, healthy Docker container, authenticated demo dashboard, and 50/50 controlled offline evaluation checks (30 valid, 8 evidence gate, 6 JSON schema, 6 input gate; zero live provider calls). At 00:59 local time, an in-memory metrics snapshot recorded 51 sampled API requests, 11.4 ms mean and 25 ms p95 headers-ready latency, with zero 4xx and zero 5xx responses. Snapshot uptime was 8m 26s. This is a single small, sequential interactive sample, not a load test, a network round-trip measurement, or clinical accuracy. Cloud PostgreSQL, live model inference, external monitoring, public HTTPS, EC2 stop/start recovery and final AWS charges were not demonstrated. No credentials or account identifiers are published.

A future shared demo would require an independent environment, scoped end-user IAM, HTTPS termination and secure cookies with explicitly configured trusted hosts/origins/proxy trust, managed secrets, egress and abuse controls, external monitoring, automated patching and tested recovery. A public clinical deployment is out of scope. Do not loosen these controls just to publish a URL.

### Official AWS references

- [Session Manager and port forwarding](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html)
- [Amazon Linux 2023 AMI parameters](https://docs.aws.amazon.com/linux/al2023/ug/ec2.html)
- [Docker installation on Amazon Linux](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-docker.html)
- [AWS Budgets notification delay](https://docs.aws.amazon.com/cost-management/latest/userguide/bcm-lite-view-budget.html)
- [Session logging limitations](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-logging.html)
