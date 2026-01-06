from flask import Flask, request, jsonify, render_template, send_from_directory
from flask_cors import CORS
import json
import os
import re
import base64
import hashlib

app = Flask(__name__)
CORS(app)

DATA_FILE = 'data.json'

def load_data():
    if not os.path.exists(DATA_FILE):
        return {"things": [], "policies": {}}
    with open(DATA_FILE, 'r') as f:
        return json.load(f)

def save_data(data):
    with open(DATA_FILE, 'w') as f:
        json.dump(data, f, indent=2)

def convert_aws_wildcard_to_mqtt(resource):
    # Strip "topic/" prefix or ARN prefix if present
    # Assuming Resource is just the topic filter or starts with topic/
    if resource.startswith('topic/'):
        resource = resource[6:]
    
    # AWS * matches everything.
    # In MQTT, # matches everything at the end.
    # + matches single level.
    
    # Simple Heuristic:
    # If it ends with *, replace with #
    # If it has * in the middle, it's tough.
    # Let's assume standard usage: topic/* -> topic/#
    
    if resource == '*':
        return '#'
    
    if resource.endswith('/*'):
        return resource[:-2] + '/#'
    
    # Handle ? -> + (single char vs single level? AWS ? is single char)
    # But for demo, let's map ? to + if user intends single level wildcard
    # Actually AWS uses * for multi-level.
    
    return resource.replace('*', '#').replace('?', '+')

def mqtt_match(filter, topic):
    # Implement standard MQTT matching using Regex
    # Escape special regex chars
    regex = re.escape(filter)
    
    # Convert MQTT wildcards to Regex
    # + -> [^/]+ (one level)
    # # -> .* (multi level)
    # We need to be careful with replacement order and escaping.
    # Since we escaped first, + is \+ and # is \#
    
    regex = regex.replace(r'\#', '.*').replace(r'\+', '[^/]*')
    
    # Anchor
    regex = '^' + regex + '$'
    
    return re.match(regex, topic) is not None

def get_emqx_acls(thing_name, policies_data):
    # Returns list of dicts: {clientid, permission, action, topic}
    
    thing = next((t for t in data['things'] if t['thingName'] == thing_name), None)
    if not thing:
        return []
        
    policy_names = thing.get('policyNames', [])
    
    deny_rules = []
    allow_rules = []
    
    for policy_name in policy_names:
        policy = policies_data.get(policy_name)
        if not policy:
            continue
            
        for statement in policy.get('Statement', []):
            effect = statement.get('Effect')
            actions = statement.get('Action')
            resources = statement.get('Resource')
            
            if isinstance(actions, str): actions = [actions]
            if isinstance(resources, str): resources = [resources]
            
            for res in resources:
                mqtt_topic = convert_aws_wildcard_to_mqtt(res)
                
                for act in actions:
                    mqtt_action = 'all'
                    if act == 'iot:Publish': mqtt_action = 'publish'
                    elif act == 'iot:Subscribe': mqtt_action = 'subscribe'
                    elif act == 'iot:Connect': continue # Handled in auth
                    elif act == 'iot:*' or act == '*': mqtt_action = 'all'
                    elif act.startswith('iot:'): continue # Ignore other actions
                    
                    rule = {
                        'clientid': thing_name,
                        'permission': effect.lower(),
                        'action': mqtt_action,
                        'topic': mqtt_topic
                    }
                    
                    if effect == 'Deny':
                        deny_rules.append(rule)
                    else:
                        allow_rules.append(rule)
                        
    # Deny first, then Allow
    return deny_rules + allow_rules

def check_acls(acls, action, topic):
    # action: publish or subscribe
    
    # Default deny
    result = 'deny'
    
    for rule in acls:
        # Check Action
        if rule['action'] != 'all' and rule['action'] != action:
            continue
            
        # Check Topic
        if mqtt_match(rule['topic'], topic):
             if rule['permission'] == 'deny':
                 return False
             if rule['permission'] == 'allow':
                 return True
                 
    return False

# Load data initially
data = load_data()

@app.route('/api/data', methods=['GET', 'POST'])
def handle_data():
    global data
    if request.method == 'POST':
        data = request.json
        save_data(data)
        return jsonify({"status": "ok"})
    return jsonify(data)

@app.route('/api/acls/<clientid>', methods=['GET'])
def get_acls_api(clientid):
    acls = get_emqx_acls(clientid, data['policies'])
    return jsonify(acls)

@app.route('/auth', methods=['POST'])
def auth():
    # EMQX calls this for authentication
    req = request.json
    print(f"Auth Request: {json.dumps(req)}")
    clientid = req.get('clientid')
    cert_b64 = req.get('username')
    if not cert_b64:
        print(f"Auth failed: No certificate data for client {client_id}")
        return jsonify({"result": "deny"}), 400
    
    cert_der = base64.b64decode(cert_b64)
    # Get Certificate ID
    cert_id = hashlib.sha256(cert_der).hexdigest()
    print(f"Certificate ID: {cert_id}")

    # Logic: Check if Thing exists
    # We try to match clientid or cert_id to thingName
    # You can use database query replace this logic
    global data
    data = load_data()
    thing = next((t for t in data['things'] if t['thingName'] == clientid or t['thingName'] == cert_cn), None)
    
    if thing:
        print(f"Auth Allow: {thing['thingName']}")
        return jsonify({"result": "allow", "is_superuser": False})
    
    print("Auth Deny")
    return jsonify({"result": "deny"})

@app.route('/authorize', methods=['POST'])
def authorize():
    # EMQX calls this for authorization
    req = request.json
    print(f"Authorize Request: {json.dumps(req)}")
    clientid = req.get('clientid')
    username = req.get('username')
    topic = req.get('topic')
    action = req.get('action') # publish or subscribe
    
    # Map EMQX action to AWS Action
    aws_action = ""
    if action == 'publish':
        aws_action = "iot:Publish"
    elif action == 'subscribe':
        aws_action = "iot:Subscribe"
    else:
        return jsonify({"result": "deny"})

    # You can use database query replace this logic
    global data
    data = load_data()
    thing = next((t for t in data['things'] if t['thingName'] == clientid or t['thingName'] == username), None)
    
    if not thing:
        print(f"Authorize Deny: clientid={clientid} action={action} topic={topic} - Thing not found")
        return jsonify({"result": "deny"})
    
    # Convert AWS Policy to EMQX ACLs
    acls = get_emqx_acls(thing['thingName'], data['policies'])
    
    # Check against ACLs
    if check_acls(acls, action, topic):
         print(f"Authorize Allow: clientid={clientid} action={action} topic={topic}")
         return jsonify({"result": "allow"})
         
    print(f"Authorize Deny: clientid={clientid} action={action} topic={topic}")
    return jsonify({"result": "deny"})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5050)
