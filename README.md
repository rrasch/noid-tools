# noid-tools

Tools to manage a NOID database environment.

After an upgrade of **glibc**, it is possible for the NOID database environment to become unusable and require recreation. The `rebuild_noid_env.py` script can be used to rebuild the environment, assuming **libdb** itself has not also been upgraded.

---

## Requirements

The scripts require the Python Berkeley DB library. On **RHEL 8**, the packaged version requires **Python 3.6**.

To install Python 3.6 *without disturbing any existing Python installations*, run `dnf` with the `noscripts` option. This allows Python 3.12 (or another system default) to remain the default `python3` binary.

```sh
sudo dnf install --setopt=tsflags=noscripts python36
```

Next, install the Berkeley DB module:

```sh
sudo dnf install python3-bsddb3
```

---

## Installation

Check out the repository and copy it into an installation directory of your choosing. In this example, we will use `/usr/local` for the rest of the document.

```sh
cd /tmp
git clone https://github.com/rrasch/noid-tools.git
sudo cp -a noid-tools /usr/local
```

---

## Usage

### Backup existing NOID databases

Before making any changes, back up the existing NOID database directory. The example below uses a timestamped backup, but you may use any scheme that fits your environment.

```sh
cp -a /usr/local/noid "/usr/local/noid-$(date +%Y%m%d-%H%M%S)"
```

### Switch to the apache user

Since the NOID database files are typically owned by the `apache` user, it is often easiest to run the rebuild as that user:

```sh
sudo su - -s /bin/bash apache
```

### Rebuild the database environment

To rebuild the database environment, run the `rebuild_noid_env.py` script and pass the name of the database you wish to rebuild.

For example, to rebuild the `testing` database (assuming the repository is installed in `/usr/local`):

```sh
/usr/local/noid-tools/rebuild_noid_env.py testing
```

### Verify the rebuild

You can confirm that the rebuild was successful by printing out identifiers from the database:

```sh
/usr/local/noid-tools/print_noids.py testing
```

