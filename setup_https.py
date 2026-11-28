"""Create a local HTTPS certificate and Keychain password without printing secrets."""
import argparse
import getpass
import ipaddress
import os
import subprocess
from pathlib import Path

import keyring

DIR = Path.home() / "Library" / "Application Support" / "BillsDashboard" / "tls"

def main():
    parser = argparse.ArgumentParser(description="Prepare the optional local HTTPS gateway.")
    parser.add_argument("address", help="Studio's local IPv4 address")
    address = str(ipaddress.IPv4Address(parser.parse_args().address))
    DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    DIR.chmod(0o700)
    paths = [DIR / name for name in ("ca.key", "ca.crt", "server.key", "server.crt")]
    if any(p.exists() for p in paths):
        raise SystemExit("TLS material already exists. Back it up and renew it separately.")
    password = getpass.getpass("Choose a dashboard HTTPS password (at least 12 characters): ")
    if len(password) < 12 or password != getpass.getpass("Confirm password: "):
        raise SystemExit("Password must be at least 12 characters and match.")
    subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:3072","-out",str(DIR/"ca.key")],check=True,stderr=subprocess.DEVNULL)
    (DIR/"ca.key").chmod(0o600)
    subprocess.run(["openssl","req","-x509","-new","-key",str(DIR/"ca.key"),"-sha256","-days","3650","-subj","/CN=Bat Dashboard Local CA","-out",str(DIR/"ca.crt")],check=True)
    subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(DIR/"server.key")],check=True,stderr=subprocess.DEVNULL)
    (DIR/"server.key").chmod(0o600)
    subprocess.run(["openssl","req","-new","-key",str(DIR/"server.key"),"-subj","/CN="+address,"-out",str(DIR/"server.csr")],check=True)
    (DIR/"server.ext").write_text("subjectAltName=IP:"+address+",DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n")
    subprocess.run(["openssl","x509","-req","-in",str(DIR/"server.csr"),"-CA",str(DIR/"ca.crt"),"-CAkey",str(DIR/"ca.key"),"-CAcreateserial","-out",str(DIR/"server.crt"),"-days","825","-sha256","-extfile",str(DIR/"server.ext")],check=True,stderr=subprocess.DEVNULL)
    keyring.set_password("Bat Dashboard HTTPS","dashboard",password)
    print("Certificate ready. Trust the local CA certificate on each device; never copy its private key.")
    print("CA certificate:", DIR/"ca.crt")
    print("HTTPS username:", os.environ.get("BAT_DASHBOARD_USER", "dashboard"))
    print("Start the HTTPS gateway with: .venv/bin/python -m backend.secure_proxy")
    print("Keep the backend bound to loopback after verifying HTTPS access.")

if __name__ == "__main__":
    main()
