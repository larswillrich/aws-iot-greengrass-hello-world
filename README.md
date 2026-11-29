# AWS IoT Greengrass Hello World

A hands-on demo of [AWS IoT Greengrass](https://aws.amazon.com/greengrass/) (v1 API), provisioned largely with Terraform and the AWS CLI. An IoT Greengrass Core runs as a Docker container on AWS Fargate, a Greengrass Lambda publishes "hello world" messages locally, and two IoT "things" exchange messages through AWS IoT Core.

It follows the official [Greengrass getting-started guide](https://docs.aws.amazon.com/greengrass/latest/developerguide/gg-gs.html), with one deliberate difference: everything that can be automated is automated, and the Greengrass Core runs in the cloud instead of on a local machine.

## What it does

* **Greengrass Core on Fargate** – the official `amazon/aws-iot-greengrass` image runs in an ECS task on Fargate. Its certificates, config and logs live on an EFS file system.
* **Greengrass Lambda** – `lambdaInGreengrassCore` (Python 3.7, Greengrass v1) publishes `Hello world! ...` to the topic `hello/world` every five seconds.
* **Two IoT things** – `thing1` publishes messages to `hello/world/pubsub`, `thing2` subscribes to it. Both connect to AWS IoT Core with their own certificates and the shared policy `PubSubToAnyTopic`.
* **Jump server** – a small SSH container on Fargate, mounted to the same EFS file system, used to copy the Greengrass certificates and config into place.

## Architecture

```
            +------------------------- AWS (eu-west-1) -------------------------+
            |                                                                   |
  thing1 -->|  AWS IoT Core  <--- MQTT (TLS, 8883) ---  Greengrass Core (ECS)    |
  thing2 -->|       ^                                     | runs lambda        |
            |       |                                     | hello/world        |
            |       +------- Greengrass group deployment --+                    |
            |                                                                   |
            |  Jump server (ECS) --- SSH ---> EFS (certs, config, logs) <--- Core|
            +-------------------------------------------------------------------+
```

## Repository structure

| Path | Purpose |
| --- | --- |
| `cluster/` | Terraform for the VPC, subnets, ECS cluster, EFS and the jump server (`jumpserver.tf`, `jumpserver.json`) |
| `cluster/jumpserver/` | Dockerfile of the SSH jump server image |
| `greengrass/` | Terraform for the IoT policy (`iot_policy.tf`) that all things share |
| `greengrass/core/` | Greengrass Core: IoT thing and certificate, ECS task and service, the Lambda, the mounted config, and `getCertsFromTerraform.sh` |
| `greengrass/core/lambda/` | Greengrass Lambda source (`greengrassHelloWorld.py`) and a packaged zip |
| `greengrass/group/` | Greengrass group definitions (JSON) and `commands.sh`, which creates the group with the AWS CLI |
| `greengrass/thing1/`, `greengrass/thing2/` | Terraform for each thing, plus `run.sh` and `run/` with the device scripts and `basicDiscovery.py` (identical copies) |
| `tests/` | Unit tests for the discovery client (`test_basic_discovery.py`) |
| `requirements-dev.txt` | Pinned Python dependency (AWS IoT Device SDK) for the things and the tests |
| `.github/workflows/ci.yml` | GitHub Actions: unit tests, ShellCheck, Terraform validate, jump server image build |

## Prerequisites

* An AWS account and credentials for the AWS CLI with permissions for IoT, Greengrass, ECS, EFS, EC2 and IAM
* [Terraform](https://developer.hashicorp.com/terraform)
* [AWS CLI](https://aws.amazon.com/cli/) v2
* `jq`
* Docker (only to build the jump server image)
* Python 3 with the pinned [AWS IoT Device SDK for Python](https://github.com/aws/aws-iot-device-sdk-python) to run the things and the tests: `python3 -m pip install -r requirements-dev.txt`

> **Costs:** the stack keeps running and incurs charges until you destroy it. The public AWS IoT endpoint, the Fargate tasks and EFS are billed. Run `terraform destroy` when you are done.

> **Region:** everything is hard-coded to `eu-west-1`. Account ID, IoT endpoint and certificate ARNs in `greengrass/group/commands.sh` and the JSON files belong to the original author and must be replaced with your own values.

## Setup

1. **Build and publish the jump server image** (optional but needed for steps 5–6). Use your own Docker Hub repository and put your SSH public key in the image:
   ```sh
   docker build --build-arg SSH_PUBLIC_KEY="$(cat ~/.ssh/id_ed25519.pub)" \
     -t <your-dockerhub-user>/jumpssh cluster/jumpserver
   docker push <your-dockerhub-user>/jumpssh
   ```
   Then update the `image` in `cluster/jumpserver.json` accordingly.

2. **Provision the network, ECS cluster and EFS:**
   ```sh
   cd cluster && terraform init && terraform apply
   ```
   The other stacks read the network, cluster and EFS IDs from `cluster/terraform.tfstate`, so this step must come first.

3. **Provision the IoT policy, the Greengrass Core and both things:**
   ```sh
   cd greengrass && terraform init && terraform apply
   cd core && terraform init && terraform apply
   cd ../thing1 && terraform init && terraform apply
   cd ../thing2 && terraform init && terraform apply
   ```
   Each stack references the policy through the local state file `greengrass/terraform.tfstate`, so apply `greengrass/` first.

4. **Create the Greengrass group.** Review and run the steps in `greengrass/group/commands.sh` one by one. They upload the Lambda version, create the device, function, core and subscription definitions and finally the group. The file is a list of commands, not a script to run unattended.

5. **Start the jump server** as an ECS task (or run the ECS service from `cluster/jumpserver.tf`) and note its public IP.

6. **Generate the Core certificates** from Terraform output:
   ```sh
   cd greengrass/core && ./getCertsFromTerraform.sh
   ```
   This writes `mounting/certs/core.cert.pem` and `mounting/certs/core.private.key`. The private key is **not** tracked by git.

7. **Copy the certificates and config to EFS** through the jump server. The jump server mounts the EFS file system root at `/mounting`, and the Core task reads `/greengrass/certs` and `/greengrass/config` from it. Copy `mounting/certs/*` to `/mounting/greengrass/certs/` and `mounting/config/*` to `/mounting/greengrass/config/` (for example with `scp -r`).

8. **Start the Greengrass Core task** (`greengrass-core-task`, see `greengrass/core/greengrassCore.tf`) and copy its public IP into the *Core device connectivity* settings of the Greengrass group.

9. **Deploy the group** in the AWS IoT Greengrass console.

10. **Check the logs** on the jump server at `/greengrass/gcc/var/log/system/runtime.log`. The Greengrass Core also writes to CloudWatch log group `/ecs/fargate-task-definition`.

11. **Run the things** in two terminals. Each script copies its certificate and key from Terraform output into `run/`, then starts the device:
    ```sh
    cd greengrass/thing2 && ./run.sh   # subscriber
    cd greengrass/thing1 && ./run.sh   # publisher
    ```
    `thing1` sends a JSON message `{"message": "...", "sequence": n}` every second. `thing2` prints every message it receives. Stop a running device with `Ctrl+C`; it disconnects cleanly.

The Lambda messages on `hello/world` can be seen in the AWS IoT console under *MQTT test client*.

## Discovery client options

`basicDiscovery.py` (used by both things) discovers the Greengrass Core of the thing's group, connects to it and publishes and/or subscribes. Run `python3 basicDiscovery.py --help` for the full list. The device scripts use the defaults shown here.

| Option | Default | Meaning |
| --- | --- | --- |
| `-e, --endpoint` | required | AWS IoT custom endpoint |
| `-r, --rootCA` | required | Root CA file |
| `-c, --cert`, `-k, --key` | required | Certificate and private key of the thing |
| `-n, --thingName` | `Bot` | Thing name, also used as MQTT client ID |
| `-t, --topic` | `sdk/test/Python` | Topic to publish to and/or subscribe to |
| `-m, --mode` | `both` | `publish`, `subscribe` or `both` |
| `-M, --message` | `Hello World!` | Text of each published message |
| `-i, --interval` | `1` | Seconds between published messages |
| `-C, --count` | `0` | Number of messages to publish, `0` means until interrupted |
| `-q, --qos` | `0` | MQTT quality of service, `0` or `1` |

Invalid combinations are rejected before any network call: missing or unreadable certificate, root CA or key files, a negative interval or count, an unknown mode or QoS value.

Example, publish five messages with QoS 1 from `thing1` without the run script:

```sh
cd greengrass/thing1/run
python3 basicDiscovery.py -e <your-endpoint> -r root-ca-cert.pem -c thing.cert.pem -k thing.private.key \
  -n thing1 -t hello/world/pubsub -m publish -M "Hello from the CLI" -C 5 -i 2 -q 1
```

## Tests and CI

* **Unit tests** cover the logic of the discovery client without AWS access: argument parsing and validation, the message payload, persisting the group CA and the publish loop (with a fake MQTT client). A further test checks that the two copies of `basicDiscovery.py` are identical.
  ```sh
  python3 -m pip install -r requirements-dev.txt
  python3 -m unittest discover -s tests -v
  ```
* **GitHub Actions** (`.github/workflows/ci.yml`) runs on pushes to `master`, on pull requests and manually:
  * `python-tests`: installs the pinned dependencies and runs the unit tests.
  * `shell-scripts`: ShellCheck on `thing1/run.sh`, `thing2/run.sh` and `core/getCertsFromTerraform.sh`.
  * `terraform-validate`: `terraform init -backend=false` and `terraform validate` for the `cluster`, `greengrass`, `greengrass/core`, `greengrass/thing1` and `greengrass/thing2` stacks. No credentials are needed and no resources are created.
  * `jumpserver-image`: builds the jump server image with a throwaway SSH key. The image is not pushed.

The CI does not run `terraform plan` or `apply`, and it does not test the Lambda, since that targets the Greengrass v1 runtime (Python 3.7).

## Configuration

There is no application configuration file. The values that have to be adapted are:

| Where | What |
| --- | --- |
| `*/provider.tf` | AWS region (`eu-west-1`) |
| `greengrass/thing1/run/device1.sh`, `greengrass/thing2/run/device2.sh` | IoT endpoint (`--endpoint`), topic and message |
| `greengrass/group/*.json`, `greengrass/group/commands.sh` | Account ID, ARNs, Lambda name |
| `greengrass/core/mounting/config/config.json` | Thing ARN, IoT and Greengrass endpoints |
| `cluster/jumpserver.json` | Jump server image |

No secret values are stored in the repository. Certificates and private keys are generated by Terraform and written to ignored or local-only paths (see `.gitignore`).

## Security notes

* Never commit certificates or private keys. `.gitignore` covers the generated files, and `getCertsFromTerraform.sh` and `run.sh` write private keys with mode `600`.

* The Greengrass Core and jump server security groups allow SSH, EFS and MQTT from `0.0.0.0/0`. Restrict these to your own IP range before using the setup for longer than a short demo.
* The IoT policy `PubSubToAnyTopic` allows `iot:*` actions on all topics and `greengrass:*`. It is meant for a demo and should be narrowed for any real use.
* The Greengrass Lambda runs on `python3.7`, which is the runtime Greengrass v1 supports.
* Private keys that were ever committed to git are compromised. If you cloned an earlier revision of this repository, rotate the core certificate in AWS IoT.

## Troubleshooting

* **`thing1`/`thing2` cannot discover the core:** the Greengrass group must be deployed (step 9) and the Core's public IP must be set in the group's connectivity settings (step 8).
* **`basicDiscovery.py` cannot find `groupCA`:** the script creates `groupCA/` on first discovery; run it from the `run/` directory (the `run.sh` scripts do this).
* **Core does not start:** check that `mounting/certs` and `mounting/config` are on the EFS volume with the expected file names.

## Next steps

* Move the things into the ECS Fargate cluster as well, so that all traffic stays inside AWS.
* Replace the remaining `aws` CLI steps with Terraform once Greengrass v1 is fully supported by the AWS provider.
* Narrow the IAM and security group rules.

## License

No license file is included in this repository. All rights remain with the author unless a license is added.
