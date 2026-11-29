# /*
# * Copyright 2010-2017 Amazon.com, Inc. or its affiliates. All Rights Reserved.
# *
# * Licensed under the Apache License, Version 2.0 (the "License").
# * You may not use this file except in compliance with the License.
# * A copy of the License is located at
# *
# *  http://aws.amazon.com/apache2.0
# *
# * or in the "license" file accompanying this file. This file is distributed
# * on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either
# * express or implied. See the License for the specific language governing
# * permissions and limitations under the License.
# */
#
# Greengrass discovery client: discovers the Greengrass Core of a group, connects
# to it and either publishes JSON messages, subscribes to a topic, or both.
# Run with --help for all options. The logic is kept in small functions so that
# it can be unit tested (see tests/test_basic_discovery.py in the repository root).

import argparse
import json
import logging
import os
import sys
import time
import uuid

from AWSIoTPythonSDK.core.greengrass.discovery.providers import DiscoveryInfoProvider
from AWSIoTPythonSDK.core.protocol.connection.cores import ProgressiveBackOffCore
from AWSIoTPythonSDK.MQTTLib import AWSIoTMQTTClient
from AWSIoTPythonSDK.exception.AWSIoTExceptions import DiscoveryInvalidRequestException

ALLOWED_MODES = ('both', 'publish', 'subscribe')
ALLOWED_QOS = (0, 1)
MAX_DISCOVERY_RETRIES = 10
DISCOVERY_TIMEOUT_SECONDS = 10
GROUP_CA_PATH = "./groupCA/"


def customOnMessage(message):
    print('Received message on topic %s: %s\n' % (message.topic, message.payload))


def build_parser():
    parser = argparse.ArgumentParser(description="Discover a Greengrass Core and publish or subscribe to a topic.")
    parser.add_argument("-e", "--endpoint", action="store", required=True, dest="host",
                        help="Your AWS IoT custom endpoint")
    parser.add_argument("-r", "--rootCA", action="store", required=True, dest="rootCAPath",
                        help="Root CA file path")
    parser.add_argument("-c", "--cert", action="store", dest="certificatePath", help="Certificate file path")
    parser.add_argument("-k", "--key", action="store", dest="privateKeyPath", help="Private key file path")
    parser.add_argument("-n", "--thingName", action="store", dest="thingName", default="Bot",
                        help="Targeted thing name")
    parser.add_argument("-t", "--topic", action="store", dest="topic", default="sdk/test/Python",
                        help="Targeted topic")
    parser.add_argument("-m", "--mode", action="store", dest="mode", default="both", choices=ALLOWED_MODES,
                        help="Operation mode: %s (default: both)" % ", ".join(ALLOWED_MODES))
    parser.add_argument("-M", "--message", action="store", dest="message", default="Hello World!",
                        help="Message to publish")
    parser.add_argument("-i", "--interval", action="store", dest="interval", type=float, default=1.0,
                        help="Seconds between published messages (default: 1)")
    parser.add_argument("-C", "--count", action="store", dest="count", type=int, default=0,
                        help="Number of messages to publish, 0 publishes until interrupted (default: 0)")
    parser.add_argument("-q", "--qos", action="store", dest="qos", type=int, choices=ALLOWED_QOS, default=0,
                        help="MQTT quality of service for publish and subscribe (default: 0)")
    return parser


def validate_args(parser, args):
    """Exits through parser.error() when the combination of arguments is invalid."""
    if not args.certificatePath or not args.privateKeyPath:
        parser.error("Missing credentials for authentication, you must specify --cert and --key args.")
    if not os.path.isfile(args.rootCAPath):
        parser.error("Root CA path does not exist {}".format(args.rootCAPath))
    if not os.path.isfile(args.certificatePath):
        parser.error("No certificate found at {}".format(args.certificatePath))
    if not os.path.isfile(args.privateKeyPath):
        parser.error("No private key found at {}".format(args.privateKeyPath))
    if args.interval < 0:
        parser.error("--interval must not be negative")
    if args.count < 0:
        parser.error("--count must not be negative")


def build_message(text, sequence):
    """Returns the JSON payload that is published: {"message": ..., "sequence": ...}."""
    return json.dumps({"message": text, "sequence": sequence})


def persist_group_ca(group_id, ca_pem, directory=GROUP_CA_PATH):
    """Writes the group CA of the discovered core to a new file and returns its path."""
    if not os.path.exists(directory):
        os.makedirs(directory)
    path = os.path.join(directory, group_id + "_CA_" + str(uuid.uuid4()) + ".crt")
    with open(path, "w") as group_ca_file:
        group_ca_file.write(ca_pem)
    return path


def discover_core(host, rootCAPath, certificatePath, privateKeyPath, thingName):
    """
    Discovers the Greengrass Core of the thing's group. Returns (groupCA path, core info).
    Exits the process when discovery fails after MAX_DISCOVERY_RETRIES attempts.
    """
    logging.getLogger("AWSIoTPythonSDK.core").debug("discovering core for %s", thingName)
    back_off_core = ProgressiveBackOffCore()
    discovery_info_provider = DiscoveryInfoProvider()
    discovery_info_provider.configureEndpoint(host)
    discovery_info_provider.configureCredentials(rootCAPath, certificatePath, privateKeyPath)
    discovery_info_provider.configureTimeout(DISCOVERY_TIMEOUT_SECONDS)

    retry_count = MAX_DISCOVERY_RETRIES
    while retry_count != 0:
        try:
            discovery_info = discovery_info_provider.discover(thingName)
            ca_list = discovery_info.getAllCas()
            core_list = discovery_info.getAllCores()

            # We only pick the first ca and core info
            group_id, ca = ca_list[0]
            core_info = core_list[0]
            print("Discovered GGC: %s from Group: %s" % (core_info.coreThingArn, group_id))

            print("Now we persist the connectivity/identity information...")
            group_ca = persist_group_ca(group_id, ca)
            print("Now proceed to the connecting flow...")
            return group_ca, core_info
        except DiscoveryInvalidRequestException as e:
            print("Invalid discovery request detected!")
            print("Type: %s" % str(type(e)))
            print("Error message: %s" % str(e))
            print("Stopping...")
            break
        except BaseException as e:
            print("Error in discovery!")
            print("Type: %s" % str(type(e)))
            print("Error message: %s" % str(e))
            retry_count -= 1
            print("\n%d/%d retries left\n" % (retry_count, MAX_DISCOVERY_RETRIES))
            print("Backing off...\n")
            back_off_core.backOff()

    print("Discovery failed after %d retries. Exiting...\n" % MAX_DISCOVERY_RETRIES)
    sys.exit(-1)


def connect_to_core(thing_name, core_info, group_ca, certificatePath, privateKeyPath):
    """Tries the core's connectivity options in order and returns the connected MQTT client."""
    client = AWSIoTMQTTClient(thing_name)
    client.configureCredentials(group_ca, privateKeyPath, certificatePath)
    client.onMessage = customOnMessage

    for connectivity_info in core_info.connectivityInfoList:
        current_host = connectivity_info.host
        current_port = connectivity_info.port
        print("Trying to connect to core at %s:%d" % (current_host, current_port))
        client.configureEndpoint(current_host, current_port)
        try:
            client.connect()
            return client
        except BaseException as e:
            print("Error in connect!")
            print("Type: %s" % str(type(e)))
            print("Error message: %s" % str(e))

    print("Cannot connect to core %s. Exiting..." % core_info.coreThingArn)
    sys.exit(-2)


def publish_loop(client, topic, text, qos, interval, count, sleep=time.sleep):
    """Publishes build_message() payloads with sequence numbers 0..count-1 (count=0: forever)."""
    sequence = 0
    while count == 0 or sequence < count:
        payload = build_message(text, sequence)
        client.publish(topic, payload, qos)
        print('Published topic %s: %s\n' % (topic, payload))
        sequence += 1
        if count == 0 or sequence < count:
            sleep(interval)
    return sequence


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    validate_args(parser, args)

    # Configure logging
    logger = logging.getLogger("AWSIoTPythonSDK.core")
    logger.setLevel(logging.DEBUG)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    logger.addHandler(stream_handler)

    group_ca, core_info = discover_core(args.host, args.rootCAPath, args.certificatePath,
                                        args.privateKeyPath, args.thingName)
    client = connect_to_core(args.thingName, core_info, group_ca, args.certificatePath, args.privateKeyPath)

    try:
        if args.mode in ('both', 'subscribe'):
            client.subscribe(args.topic, args.qos, None)
        time.sleep(2)

        if args.mode in ('both', 'publish'):
            publish_loop(client, args.topic, args.message, args.qos, args.interval, args.count)
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        print("Interrupted, disconnecting...")
    finally:
        client.disconnect()


if __name__ == "__main__":
    main()
