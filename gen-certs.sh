#!/bin/bash
# Create certs directory if it doesn't exist
mkdir -p certs
cd certs

# 1. Generate CA
openssl genrsa -out ca.key 2048
openssl req -x509 -new -nodes -key ca.key -sha256 -days 3650 -out ca.pem -subj "/CN=MyDemoCA"

# 2. Generate Server Cert
openssl genrsa -out key.pem 2048

# Create a config file for the server certificate to include SANs
cat > server.conf <<EOF
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[req_distinguished_name]
CN = localhost

[v3_req]
keyUsage = keyEncipherment, dataEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt_names

[alt_names]
DNS.1 = localhost
DNS.2 = emqx
IP.1 = 127.0.0.1
EOF


openssl req -new -key key.pem -out server.csr -config server.conf
openssl x509 -req -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out cert.pem -days 3650 -sha256 -extensions v3_req -extfile server.conf
# 3. Generate Client Cert (for testing)
openssl genrsa -out client.key 2048

# Create client config
cat > client.conf <<EOF
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[req_distinguished_name]
CN = test-device-tls

[v3_req]
keyUsage = keyEncipherment, dataEncipherment, digitalSignature
extendedKeyUsage = clientAuth
basicConstraints = CA:FALSE
EOF

openssl req -new -key client.key -out client.csr -config client.conf
openssl x509 -req -in client.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out client.pem -days 3650 -sha256 -extensions v3_req -extfile client.conf

# Copy CA to cacert.pem for EMQX/Client usage consistency
cp ca.pem cacert.pem

# Clean up temp files
rm -f server.conf server.csr client.conf client.csr
