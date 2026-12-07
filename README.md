# DairyDiary

DairyDiary is a local-first Flask app for recording dairy deliveries, maintaining customer and product lists, and creating monthly PDF bills with fixed-amount UPI QR codes. It runs on your computer and stores records as CSV files; it does not require an online account or external web service.

## Linux setup and daily launch

1. Install Python 3.10 or later. On Ubuntu/Debian, if Python or venv support is missing, install it with:

   ```sh
   sudo apt update
   sudo apt install python3 python3-venv python3-pip
   ```

   Other Linux distributions may use their package manager to install Python 3 and its `venv` package.
2. Open a terminal and change to the DairyDiary folder, for example:

   ```sh
   cd ~/Documents/DairyDiary
   ```

3. Create the local virtual environment and install the app dependencies:

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install --upgrade pip
   .venv/bin/pip install -r requirements.txt
   .venv/bin/python -c "import storage; storage.init_storage()"
   ```

   You only need to create the virtual environment and install dependencies once. These commands do not require activating the environment.
4. Start DairyDiary whenever you want to use it:

   ```sh
   cd ~/Documents/DairyDiary
   .venv/bin/python app.py
   ```

5. Open <http://127.0.0.1:5000> in your browser. Leave the terminal running while you use the app. Press **Ctrl+C** in that terminal to stop it.

The app listens only on this computer. It does not need network access from other computers.

## Windows setup (one time)

1. Install Python 3.10 or later from [python.org](https://www.python.org/downloads/). During installation, enable **Add Python to PATH**.
2. Extract or copy the DairyDiary folder to a location where you can keep its data, such as Documents.
3. Double-click `setup_dairydiary.bat` and wait for setup to finish. The script creates `.venv`, installs the requirements, and initializes local data files.
4. Setup is only needed once. For everyday use, open the DairyDiary folder and double-click **`run_dairydiary.bat`**. A command window starts the app and your browser opens at <http://127.0.0.1:5000>. Keep the command window open while using DairyDiary. When finished, return to that window and press **Ctrl+C** (or close the window) to stop the app.

If Windows asks about firewall access, DairyDiary only listens on this computer's loopback address. It does not need network access from other computers.

### If Windows says your organization blocked setup

The setup script does not upgrade pip and installs dependencies with `.venv\Scripts\python.exe -m pip install -r requirements.txt`; it does not launch `.venv\Scripts\pip.exe` directly. This avoids replacing or invoking the pip launcher executable during setup.

Windows Defender Application Control (Device Guard), App Control, or Smart App Control may still block Python itself or executables created inside `.venv\Scripts`. The setup window identifies the failed step. Note the blocked executable path/name shown in the error or Windows security notification. On a managed device, ask the device administrator to approve the official Python installation and the DairyDiary virtual environment, then run `setup_dairydiary.bat` again. If `.venv\Scripts\python.exe` is blocked, pip-module invocation cannot work until that Python executable is allowed. Do not disable or work around the organization's security controls.

## Daily use

1. Open **Settings** and enter the dairy name, owner phone, UPI ID (VPA), and optional UPI payee name.
2. Add customers and dairy products. Customer phone numbers can be entered with `+91` or a leading `0`; the app stores a normalized 10-digit number. Products need a unit and a non-negative default rate.
3. Use **Daily Entries** to choose a date. Enter quantities in the larger fields; the smaller rate field can override the product rate for that delivery. A blank or zero quantity means no delivery. Saving a date replaces that date's entries, so you can safely correct a past day.
4. Use **Monthly Bills** to choose a customer and month. The app groups deliveries by the rate actually charged, creates a PDF in `bills/YYYY-MM/`, and displays a QR code when a UPI ID and positive total are available.
5. The bill page provides a pre-filled WhatsApp link and a PDF download. On Windows, click **Copy PDF for WhatsApp**, then **Open WhatsApp** and press **Ctrl+V** in the chat to attach the copied PDF. On Linux, click **Download / View PDF**, open WhatsApp Web/Desktop, and attach that downloaded file using WhatsApp's attachment control. Review the pre-filled message before sending. **Open Bills Folder** and PDF clipboard copy are Windows-only helpers; on Linux, open the `bills/YYYY-MM/` folder in your file manager.

## Data, backups, and privacy

- Editable data is stored in `data/settings.csv`, `data/customers.csv`, `data/products.csv`, and `data/entries.csv`.
- Before a CSV is changed, DairyDiary copies the current CSV data into a timestamped folder under `backups/`. Keep regular copies of the entire DairyDiary folder on a separate drive for disaster recovery.
- Customers and products are deactivated rather than deleted, preserving historical delivery records.
- Generated invoices are saved under `bills/YYYY-MM/`. You can open them later without regenerating the delivery data.
- Do not edit the CSV files while DairyDiary is running. Stop the app before manually restoring or editing data.

## Tests and development

The project uses Python 3.10+, Flask, `qrcode[pil]`, and ReportLab. The main modules are:

- `storage.py`: CSV initialization, validation, snapshots, and customer/product/entry persistence.
- `billing.py`: monthly aggregation, UPI and WhatsApp links, QR generation, and PDF invoices.
- `app.py`: local Flask routes and platform-specific clipboard/folder helper endpoints.

Run the test suite from the DairyDiary folder using the virtual environment's Python executable.

On Linux/macOS:

```sh
.venv/bin/python test_dairydiary.py
```

On Windows:

```bat
.venv\Scripts\python.exe test_dairydiary.py
```

On macOS, create the environment with `python3 -m venv .venv` and use `.venv/bin/pip` and `.venv/bin/python`, just as on Linux. On Windows, use `setup_dairydiary.bat` to create the environment and install requirements.

The automated `unittest` suite uses temporary directories for storage, billing, PDF, and route workflow checks. Fixed-amount UPI QR codes, PDFs, and WhatsApp links work cross-platform. Copying a PDF directly to the clipboard and opening the bills folder from the app are currently Windows-only; on Linux/macOS download the PDF and attach it in WhatsApp manually, and use your file manager to browse the bills folder.
