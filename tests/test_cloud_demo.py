"""Static infrastructure invariants. Actual Docker smoke runs in cloud-demo.yml."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class CloudDemoTests(unittest.TestCase):
    def setUp(self):
        self.resources = json.loads((ROOT / "deploy/aws/template.json").read_text())["Resources"]

    def test_no_inbound_network_access(self):
        groups = [r["Properties"] for r in self.resources.values() if r["Type"] == "AWS::EC2::SecurityGroup"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["SecurityGroupIngress"], [])
        self.assertFalse(any(r["Type"] == "AWS::EC2::SecurityGroupIngress" for r in self.resources.values()))
        self.assertEqual(groups[0]["SecurityGroupEgress"], [{"IpProtocol":"tcp","FromPort":443,"ToPort":443,"CidrIp":"0.0.0.0/0"}])

    def test_instance_limits_and_storage(self):
        instances = [r["Properties"] for r in self.resources.values() if r["Type"] == "AWS::EC2::Instance"]
        self.assertEqual(len(instances), 1)
        instance = instances[0]
        self.assertEqual(instance["InstanceType"], "t3.small")
        self.assertEqual(instance["CreditSpecification"]["CPUCredits"], "standard")
        self.assertEqual(instance["MetadataOptions"]["HttpTokens"], "required")
        self.assertEqual(instance["MetadataOptions"]["HttpPutResponseHopLimit"], 1)
        self.assertNotIn("KeyName", instance)
        self.assertEqual(instance["NetworkInterfaces"][0]["GroupSet"], [{"Ref":"DemoSecurityGroup"}])
        ebs = instance["BlockDeviceMappings"][0]["Ebs"]
        self.assertTrue(ebs["Encrypted"])
        self.assertTrue(ebs["DeleteOnTermination"])
        self.assertEqual(ebs["VolumeSize"], 20)

    def test_instance_role_is_ssm_only(self):
        role = self.resources["SessionRole"]["Properties"]
        self.assertEqual(role["ManagedPolicyArns"], [{"Fn::Sub":"arn:${AWS::Partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"}])
        self.assertNotIn("Policies", role)
        self.assertEqual(role["AssumeRolePolicyDocument"]["Statement"][0]["Principal"], {"Service":"ec2.amazonaws.com"})

    def test_launcher_offline_secretless_loopback(self):
        shell = (ROOT / "deploy/aws/start-demo.sh").read_text()
        for required in ("--publish 127.0.0.1:8000:8000", "--read-only", "--cap-drop ALL",
                         "DOCTORAI_MODEL_MODE=demo", "DOCTORAI_ENABLE_BENCHMARK=0",
                         "--env GEMINI_API_KEY= --env OPENAI_API_KEY=", "--memory 1400m"):
            self.assertIn(required, shell)
        self.assertNotIn("--env-file", shell)
        self.assertNotIn("--privileged", shell)

if __name__ == "__main__":
    unittest.main()
