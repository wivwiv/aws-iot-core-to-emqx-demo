from awscrt import mqtt, http
from awsiot import mqtt_connection_builder
import sys
import threading
import time
from awscrt import io

# Enable logging
io.init_logging(io.LogLevel.Warn, 'stderr')

# Configuration
ENDPOINT = "127.0.0.1"
PORT = 1883
CLIENT_ID = "test-device"
TOPIC = "test/topic"
MESSAGE = "Hello from AWS IoT SDK to EMQX!"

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
    
    socket_options = io.SocketOptions()
    mqtt_client = mqtt.Client(client_bootstrap)
    mqtt_connection = mqtt.Connection(
        client=mqtt_client,
        host_name=ENDPOINT,
        port=PORT,
        client_id=CLIENT_ID,
        clean_session=False,
        keep_alive_secs=6,
        on_connection_interrupted=on_connection_interrupted,
        on_connection_resumed=on_connection_resumed,
        reconnect_min_timeout_secs=1,
        reconnect_max_timeout_secs=30,
        socket_options=socket_options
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
    print(f"Publishing message to topic '{TOPIC}'...")
    mqtt_connection.publish(
        topic=TOPIC,
        payload=MESSAGE,
        qos=mqtt.QoS.AT_LEAST_ONCE
    )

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
