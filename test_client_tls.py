from awscrt import mqtt, http, io
from awsiot import mqtt_connection_builder
import sys
import threading
import time

# Enable logging
io.init_logging(io.LogLevel.Warn, 'stderr')

# Configuration
ENDPOINT = "emqx"
PORT = 8883
CLIENT_ID = "test-device-tls"
TOPIC = "test/topic"
MESSAGE = "Hello from AWS IoT SDK (TLS) to EMQX!"

# Paths to certificates
CERT_PATH = "certs/client.pem"
KEY_PATH = "certs/client.key"
ROOT_CA_PATH = "certs/cacert.pem"

received_count = 0
received_all_event = threading.Event()

def on_connection_interrupted(connection, error, **kwargs):
    print("Connection interrupted. error: {}".format(error))

def on_connection_resumed(connection, return_code, session_present, **kwargs):
    print("Connection resumed. return_code: {} session_present: {}".format(return_code, session_present))

def on_message_received(topic, payload, dup, qos, retain, **kwargs):
    print("Received message from topic '{}': {}".format(topic, payload))
    global received_count
    received_count += 1
    if received_count == 1:
        received_all_event.set()

if __name__ == '__main__':
    # Spin up resources
    event_loop_group = io.EventLoopGroup(1)
    host_resolver = io.DefaultHostResolver(event_loop_group)
    client_bootstrap = io.ClientBootstrap(event_loop_group, host_resolver)

    print(f"Connecting to {ENDPOINT} with client ID '{CLIENT_ID}'...")

    mqtt_connection = mqtt_connection_builder.mtls_from_path(
        endpoint=ENDPOINT,
        port=PORT,
        cert_filepath=CERT_PATH,
        pri_key_filepath=KEY_PATH,
        ca_filepath=ROOT_CA_PATH,
        client_bootstrap=client_bootstrap,
        on_connection_interrupted=on_connection_interrupted,
        on_connection_resumed=on_connection_resumed,
        client_id=CLIENT_ID,
        clean_session=False,
        keep_alive_secs=6
    )

    connect_future = mqtt_connection.connect()

    # Future.result() waits until a result is available
    connect_future.result()
    print("Connected!")

    # Subscribe
    print(f"Subscribing to topic '{TOPIC}'...")
    subscribe_future, packet_id = mqtt_connection.subscribe(
        topic=TOPIC,
        qos=mqtt.QoS.AT_LEAST_ONCE,
        callback=on_message_received
    )
    subscribe_result = subscribe_future.result()
    print(f"Subscribed with {str(subscribe_result['qos'])}")

    # Publish
    print(f"Publishing 10 messages to topic '{TOPIC}' with 1s interval...")
    for i in range(10):
        ts = int(time.time())
        payload = f"{MESSAGE} #{i+1} @ {ts}"
        mqtt_connection.publish(
            topic=TOPIC,
            payload=payload,
            qos=mqtt.QoS.AT_LEAST_ONCE
        )
        time.sleep(1)

    # Wait for all messages to be received.
    if received_count == 0:
        print("Waiting for all messages to be received...")

    received_all_event.wait(timeout=10)
    print("{} message(s) received.".format(received_count))

    # Disconnect
    print("Disconnecting...")
    disconnect_future = mqtt_connection.disconnect()
    disconnect_future.result()
    print("Disconnected!")
