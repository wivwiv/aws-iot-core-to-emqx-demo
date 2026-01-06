# Migration from AWS IoT Core to EMQX: Solution Demo

This document provides a detailed guide on how to smoothly migrate AWS IoT Core workloads to **EMQX 6.1** without modifying the AWS IoT SDK. We will build a backend service using Python Flask to simulate AWS IoT Core's authentication and authorization logic, integrated via EMQX's HTTP authentication/authorization (AuthN/AuthZ) hooks.

Please refer to the [Quick Start](#4-quick-start) section to complete the setup of the demo environment.

If you need a Chinese version of this document, please refer to the [中文版](readme-zh.md).

## 1. Background & Objectives

In the process of migrating IoT platforms, the biggest pain point is often the modification of firmware on existing devices. AWS IoT Core utilizes mutual TLS (mTLS) authentication and features flexible JSON-based policies. To achieve a **zero-code-modification** migration, we need:

1. **Protocol Compatibility**: EMQX supports MQTT over TLS with flexible configuration.
2. **Authentication Compatibility**: Retain existing device certificates. Beyond the TLS layer validation, EMQX verifies the validity of certificate information via HTTP extension hooks.
3. **Permission Policy Compatibility**: AWS IoT Policies are JSON-based policy documents. We will implement a simple translation layer to map AWS Policies to EMQX Publish/Subscribe permissions.

## 2. Solution Architecture

This demo includes the following components:

* **Access Layer (EMQX)**: EMQX 6.1.0 running in Docker, an MQTT Platform that can be deployed in any cloud service. It is configured with HTTP authentication and authorization, with mutual TLS (mTLS) enabled.
* **Authentication**: Validates device certificates via the HTTP POST `/auth` interface.
* **Authorization**: Validates device Publish/Subscribe permissions via the HTTP POST `/authorize` interface.
* **Certificates**: Uses the same certificates as AWS IoT Core for mutual authentication to ensure the legitimacy of the device identity.


* **Control Layer (Flask App)**:
* Provides HTTP interfaces for EMQX to query authentication (AuthN) and authorization (AuthZ).
* Parses and simulates AWS IoT Policy logic.
* Provides a Web management UI.


* **Data Layer (JSON)**: Simulates the AWS IoT Core Registry, storing Thing and Policy information.
* **Device Side**: Uses the `aws-iot-device-sdk-python-v2`. No logic changes are required—the device only needs to point to the EMQX address.

```mermaid
graph TD
    Device[Device (AWS IoT SDK)] -->|MQTTS (8883)| EMQX
    EMQX -->|HTTP POST /auth| Flask[Flask Backend]
    EMQX -->|HTTP POST /authorize| Flask
    Flask <-->|Read/Write| JSON[data.json]
    User[User] -->|Web UI| Flask

```

## 3. Prerequisites

* Docker & Docker Compose
* Python 3.8+
* OpenSSL (for generating test certificates)

## 4. Quick Start

### 4.1 Environment Setup & Certificate Generation

First, we need to generate a set of test CA and client certificates to simulate the AWS IoT certificate hierarchy.

```bash
# Grant execution permissions to the script and run it
chmod +x gen-certs.sh
./gen-certs.sh

```

The script will generate files such as `ca.pem`, `cert.pem` (Server), and `client.pem` (Device) in the `certs/` directory.

**Certificate Information:**

* **CA Certificate**: `certs/ca.pem`
* **Server Certificate**: `certs/cert.pem`
* Common Name (CN) is `emqx`
* Validity: 1 year


* **Device Certificate**: `certs/client.pem`
* Common Name (CN) is `test-device-tls`
* Validity: 1 year



During actual operation, the device side must use `emqx` as the server hostname to connect; otherwise, validation will fail. You can regenerate the server certificate and set the Common Name (CN) to the server's IP address or domain name.

### 4.2 Start Services (EMQX + Auth Backend)

Use Docker Compose to start EMQX and the Python authentication backend service.

```bash
docker compose up -d

```

This will start:

* **emqx**: Running on ports 1883 (TCP) and 8883 (SSL/TLS).
* Mutual TLS authentication is enabled, requiring the device to provide a certificate.
* To perform other configurations or view device status, you can open the EMQX Web Dashboard (default port 18083, username `admin`, password `public`).


* **app**: The authentication service running on port 5050, using `data.json` to store Thing and Policy information.

### 4.3 Verify Migration (Run Client)

We provide a test script `test_client_tls.py` using the AWS IoT SDK, which connects to EMQX using mutual TLS. You can run it using the Python environment in Docker Compose without needing to install complex dependencies locally.

```bash
docker compose run --rm client sh -c "pip install -r requirements.txt && python3 test_client_tls.py"

```

**Expected Output**:

```text
Connecting to emqx with client ID 'test-device-tls'...
Connected!
Subscribing to topic 'test/topic'...
Subscribed with QoS.AT_LEAST_ONCE
Publishing 10 messages to topic 'test/topic' with 1s interval...
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #1 @ 1767680553'
...
10 message(s) received.
Disconnecting...
Disconnected!

```

If you see the logs above, it means the device successfully connected through EMQX and passed the authentication and authorization performed by our Python backend.

## 5. Core Implementation Analysis

### 5.1 EMQX Configuration

In `config/emqx.conf`, we configured `password_based` authentication and HTTP authorization. The key point is that we set TLS to `verify_peer` while allowing the connection (for demo purposes; a CA should be imported in production) and pass the certificate information to the backend.

#### Listener Configuration

Force the client to provide a certificate (`verify_peer`) to ensure that only devices with valid certificates can initiate a TLS handshake.

```hocon

listeners.ssl.default {
  bind = 8883
  ssl_options {
    keyfile = "etc/certs/key.pem"
    certfile = "etc/certs/cert.pem"
    cacertfile = "etc/certs/cacert.pem"
    verify = verify_peer
    fail_if_no_peer_cert = true
  }
}

```

#### MQTT Configuration

Set the PEM content of the client certificate as the username so it can be verified at the backend.

```hocon
mqtt.peer_cert_as_username = pem

```

#### Authentication Configuration

```hocon
authentication = [
  {
    mechanism = "password_based"
    backend = "http"
    method = "post"
    url = "http://app:5050/auth"
    headers {
      "content-type" = "application/json"
    }
    body {
      clientid = "${clientid}"
      username = "${username}"
      password = "${password}"
      cert_cn = "${cert_common_name}"
      # cert_pem = "${cert_pem}"
    }
  }
]
```

EMQX sends an HTTP POST request to the configured URL carrying client information.

**Request Example**:

```json
{
  "clientid": "test-device-tls",
  "username": "MIIDKjCCAhKgAwIBAgIUYu...",
  "cert_cn": "test-device-tls"
}

```

* `username`: Since `mqtt.peer_cert_as_username = pem` is configured, this is the PEM content of the client certificate.
* `cert_cn`: The Common Name of the client certificate.

**Response Example**:

* Allow connection: `{"result": "allow", "is_superuser": false}`
* Deny connection: `{"result": "deny"}`

#### Authorization

In addition to authentication, we configured HTTP authorization. When a device attempts to publish or subscribe, EMQX requests the `/authorize` interface.

```hocon
authorization {
  sources = [
    {
      type = http
      url = "http://app:5050/authorize"
      body {
        clientid = "${clientid}"
        topic = "${topic}"
        action = "${action}"
      }
    }
  ]
}

```

### 5.2 Python Implementation of Client Authentication

In the core logic of AWS IoT, the association is not automatically achieved through the CN (Common Name), but through the mapping relationship of the **Certificate ID** in the AWS backend database.

When a certificate is uploaded to AWS or generated by AWS, AWS creates a unique Certificate ID for it (which is the SHA-256 hash of the certificate's public key).

* **Association Method**: A record is created in the AWS IoT database: `CertificateID <-> ThingName`.
* **Upon Connection**: When a device connects, AWS identifies the certificate ID and queries the database: "Which Thing is associated with this ID?".
* **Conclusion**: Even if your certificate CN says "MyDevice", if you associated (Attached) it to a Thing named "Robot_A" in the console, the cloud sees this device as "Robot_A".

In `app.py`, the `/auth` interface receives the certificate information passed from EMQX.

1. **Extract Certificate**: Obtain the PEM certificate content from the `username` field and decode it into DER format.
2. **Calculate Fingerprint**: Compute the SHA-256 hash of the certificate to get the Certificate ID (simulating AWS IoT logic).
3. **Association Query**: Search for the Thing corresponding to that Certificate ID (or Thing Name) in `data.json`.
4. **Verify Result**: If the associated Thing is found, allow the connection; otherwise, deny it.

```python
# Schematic of core logic in app.py
def auth():
    req = request.json
    cert_pem = req.get('username')
    # In a real project, the Thing should be looked up in the database via Cert ID
    # This Demo simplifies this by matching the Client ID directly
    if find_thing_by_clientid(req.get('clientid')):
        return jsonify({"result": "allow"})
    return jsonify({"result": "deny"})

```

### 5.3 Python Simulation of AWS Policy

In `app.py`, we implemented a simple Policy evaluator. The structure of an AWS Policy is as follows:

The `data.json` file simulates the AWS IoT Registry, containing definitions for devices (Things) and policies (Policies).

```json
{
  "things": [
    {
      "thingName": "test-device-tls",
      "policyNames": ["TestPolicy"],
      "certId": "test-device-tls" 
    }
  ],
  "policies": {
    "TestPolicy": {
      "Version": "2012-10-17",
      "Statement": [
        {
          "Effect": "Allow",
          "Action": ["iot:Publish", "iot:Subscribe"],
          "Resource": ["test/topic"]
        }
      ]
    }
  }
}

```

When EMQX requests `/authorize`, we map the MQTT Action (`publish`/`subscribe`) to the AWS Action (`iot:Publish`/`iot:Subscribe`) and check for resource matching.

## 6. Summary

By introducing a lightweight adaptation layer, we successfully achieved a seamless migration from AWS IoT Core to EMQX. EMQX's powerful HTTP extension capabilities allow us to reuse existing business logic and data models, greatly reducing migration costs.