# Movie Magic — Smart Movie Ticket Booking System Using AWS

**Tagline:** *YOUR MOVIE. YOUR SEATS. YOUR EXPERIENCE.*

Movie Magic is a full-stack, cloud-based online movie ticket booking application built with **Python 3, Flask, Bootstrap 5, Boto3, Amazon DynamoDB, Amazon SNS, AWS IAM, Amazon VPC, and Amazon EC2** (served via **Gunicorn + Nginx**).

> **Payment Disclaimer:** Ticket checkout uses a **simulated payment flow** for academic demonstration. No real money or card/UPI charges are processed.

---

## Architecture & AWS Services

- **Amazon EC2 (Ubuntu LTS):** Hosts the Flask web application behind Nginx and Gunicorn (`systemd` service).
- **Amazon DynamoDB:** Primary NoSQL database across 8 tables (`MovieMagic_Users`, `MovieMagic_Movies`, `MovieMagic_Theatres`, `MovieMagic_Shows`, `MovieMagic_Bookings`, `MovieMagic_Seats`, `MovieMagic_Snacks`, `MovieMagic_SnackOrders`) with Global Secondary Indexes and atomic `TransactWriteItems` seat locking.
- **Amazon SNS (`MovieMagicNotifications`):** Sends booking confirmation email notifications after successful atomic bookings.
- **AWS IAM (`MovieMagicEC2Role`):** Least-privilege IAM instance profile attached to EC2 so `boto3` requires **zero hardcoded AWS keys**.
- **Amazon VPC:** Cloud networking boundary with security groups restricting SSH (`22`) to the admin IP while opening HTTP (`80`) and HTTPS (`443`).

---

## Project Structure

```text
MovieMagic/
├── app.py
├── config.py
├── dynamodb_setup.py
├── sample_data.py
├── requirements.txt
├── .env.example
├── .gitignore
├── services/
│   ├── __init__.py
│   ├── auth_service.py
│   ├── booking_service.py
│   ├── dynamodb_service.py
│   └── sns_service.py
├── templates/
│   ├── base.html, index.html, register.html, login.html
│   ├── movies.html, movie_details.html, theatres.html, seats.html
│   ├── snacks.html, snack_confirmation.html
│   ├── confirmation.html, my_bookings.html, about.html, contact.html
│   ├── admin_login.html, admin_dashboard.html, manage_movies.html
│   ├── manage_theatres.html, manage_shows.html, manage_bookings.html
│   ├── manage_users.html, manage_snacks.html, error.html
├── static/
│   ├── css/style.css
│   ├── js/main.js
│   └── images/
├── scripts/
│   ├── create_admin.py
│   └── create_sns_topic.py
├── tests/
│   ├── conftest.py
│   ├── test_auth.py
│   ├── test_booking.py
│   ├── test_edge_cases.py
│   ├── test_routes.py
│   └── test_snacks.py
└── deployment/
    ├── deploy_ubuntu.sh
    ├── iam-policy-least-privilege.json
    ├── movie-magic.service
    └── nginx.conf
```

---

## Snacks & Beverages Feature

Movie Magic includes an integrated cinema concession store backed by Amazon DynamoDB:

- **DynamoDB Tables:**
  - `MovieMagic_Snacks` (Partition Key: `snack_id`, GSI: `category-index`) stores snack names, categories (`Popcorn`, `Beverages`, `Combos`), prices, images, and availability.
  - `MovieMagic_SnackOrders` (Partition Key: `order_id`, GSIs: `user_id-index`, `booking_id-index`) stores both standalone counter orders and snack orders linked to movie ticket bookings.
- **Customer Flows:**
  - Browse `/snacks`, filter by category, add/increment/decrement/remove items in the cart, and either check out directly (`/snacks/checkout`) or continue to `/seats/<show_id>` where snack charges and movie ticket charges are itemized separately and combined into the final total.
  - Note: If updating an existing AWS deployment, re-run `python dynamodb_setup.py`, `python sample_data.py`, and update your `MovieMagicEC2Role` IAM policy using `deployment/iam-policy-least-privilege.json` so EC2 can access `MovieMagic_Snacks` and `MovieMagic_SnackOrders`.
- **Admin Management (`/admin/snacks`):**
  - Add new snacks, edit names/prices/images/categories, toggle availability (`Available` / `Out of Stock`), delete snacks, and view recent snack orders.

---

## Local Setup & Testing

### 1. Create Virtual Environment & Install Dependencies

```bash
python -m venv venv
```

Windows:
```powershell
venv\Scripts\activate
```

Linux / macOS:
```bash
source venv/bin/activate
```

Install packages:
```bash
pip install -r requirements.txt
```

### 2. Run Automated Tests (Mocked AWS via Moto)

```bash
pytest -v
```

### 3. Run Locally

Option A — **Connected to Real AWS DynamoDB & SNS** (requires AWS CLI profile or environment credentials):
```bash
cp .env.example .env
# Edit .env with AWS_REGION, SNS_TOPIC_ARN, FLASK_SECRET_KEY, FLASK_ENV=development
python dynamodb_setup.py
python sample_data.py
python scripts/create_admin.py --email admin@moviemagic.local
python app.py
```

Option B — **Local Demo Mode without AWS Account (`USE_MOCK_AWS=true`)**:
```bash
# PowerShell
$env:USE_MOCK_AWS="true"; $env:FLASK_ENV="development"; $env:ALLOW_HTTP_SESSION="true"; python app.py
```
Open: `http://127.0.0.1:5000`  
Demo admin login (when `USE_MOCK_AWS=true`): `admin@moviemagic.local` / `Admin@12345`

---

## Amazon SNS Setup Instructions

You can create the topic via script or AWS Console:

```bash
python scripts/create_sns_topic.py --region ap-south-1 --email your-email@example.com
```

Or manually in AWS Console:

1. Open **AWS Console -> Amazon SNS -> Topics -> Create topic**.
2. Choose **Standard** type and name it `MovieMagicNotifications`. Copy the **Topic ARN**.
3. Click **Create subscription**:
   - **Protocol:** `Email`
   - **Endpoint:** Your email address
4. Open your inbox and click **Confirm subscription** in the AWS confirmation email.
5. Add the Topic ARN to `.env` as `SNS_TOPIC_ARN=arn:aws:sns:ap-south-1:YOUR_ACCOUNT_ID:MovieMagicNotifications`.
6. Ensure `MovieMagicEC2Role` allows `sns:Publish` on that exact topic ARN (see `deployment/iam-policy-least-privilege.json`).
7. **Note on SNS Fan-Out:** A standard SNS email topic delivers published booking alerts to all confirmed subscribers on the topic. To route emails only to a specific customer in production, attach SNS subscription filter policies on `customer_email` or integrate Amazon SES.

---

## AWS IAM Least-Privilege Role Setup

1. Open **AWS Console -> IAM -> Policies -> Create policy**.
2. Paste JSON from `deployment/iam-policy-least-privilege.json`, replacing `YOUR_ACCOUNT_ID` (and region if not `ap-south-1`).
3. Name the policy `MovieMagicLeastPrivilegePolicy`.
4. Open **IAM -> Roles -> Create role**:
   - **Trusted entity:** `AWS service` -> `EC2`
   - **Attach policy:** `MovieMagicLeastPrivilegePolicy` (do **not** attach `AdministratorAccess`).
   - **Role name:** `MovieMagicEC2Role`
5. Attach `MovieMagicEC2Role` to your EC2 instance under **Actions -> Security -> Modify IAM role**.

---

## AWS EC2 Production Deployment (Ubuntu LTS + Gunicorn + Nginx)

1. **Launch EC2 Instance:** Ubuntu Server 24.04/22.04 LTS (`t3.micro` or `t2.micro`) inside your VPC public subnet with Auto-assign public IP enabled.
2. **Create/Select SSH Key Pair** (`movie-magic-key.pem`).
3. **Configure Security Group:**
   - Inbound SSH (`22`): **My IP only**
   - Inbound HTTP (`80`): `0.0.0.0/0`
   - Inbound HTTPS (`443`): `0.0.0.0/0`
4. **Attach IAM Role:** `MovieMagicEC2Role`.
5. **Connect via SSH:**
   ```bash
   ssh -i movie-magic-key.pem ubuntu@YOUR_EC2_PUBLIC_IP
   ```
6. **Install System Packages:**
   ```bash
   sudo apt update && sudo apt upgrade -y
   sudo apt install -y python3 python3-pip python3-venv nginx git certbot python3-certbot-nginx
   ```
7. **Upload Project (Git or SCP):**
   ```bash
   cd /home/ubuntu
   git clone YOUR_REPO_URL MovieMagic
   # OR from local machine: scp -i movie-magic-key.pem -r MovieMagic ubuntu@YOUR_EC2_PUBLIC_IP:/home/ubuntu/
   cd /home/ubuntu/MovieMagic
   ```
8. **Create Virtualenv & Install Requirements:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install --upgrade pip
   pip install -r requirements.txt
   ```
9. **Configure `.env`:**
   ```bash
   cp .env.example .env
   nano .env
   ```
   Set:
   ```env
   AWS_REGION=ap-south-1
   SNS_TOPIC_ARN=arn:aws:sns:ap-south-1:YOUR_ACCOUNT_ID:MovieMagicNotifications
   FLASK_SECRET_KEY=<generate-strong-random-hex-key>
   FLASK_ENV=production
   # Set ALLOW_HTTP_SESSION=true ONLY before HTTPS/TLS is configured if testing login over plain HTTP
   ALLOW_HTTP_SESSION=true
   ```
10. **Initialize DynamoDB Tables, Sample Data & Admin Account:**
    *(Note: Give the EC2 role temporary `dynamodb:CreateTable` permission or run `dynamodb_setup.py` once from your admin AWS session before locking down the EC2 policy.)*
    ```bash
    python dynamodb_setup.py
    python sample_data.py
    python scripts/create_admin.py --email admin@yourdomain.com
    ```
11. **Configure Gunicorn Systemd Service:**
    ```bash
    sudo cp deployment/movie-magic.service /etc/systemd/system/movie-magic.service
    sudo systemctl daemon-reload
    sudo systemctl enable movie-magic
    sudo systemctl start movie-magic
    sudo systemctl status movie-magic
    ```
12. **Configure Nginx Reverse Proxy:**
    ```bash
    sudo cp deployment/nginx.conf /etc/nginx/sites-available/movie-magic
    sudo nano /etc/nginx/sites-available/movie-magic   # replace YOUR_EC2_PUBLIC_IP_OR_DOMAIN
    sudo ln -s /etc/nginx/sites-available/movie-magic /etc/nginx/sites-enabled/
    sudo rm -f /etc/nginx/sites-enabled/default
    sudo nginx -t
    sudo systemctl restart nginx
    ```
13. **Verify Public Website:**
    Open `http://YOUR_EC2_PUBLIC_IP` in your browser and test `/health`.
    *(Tip: You can also run `bash deployment/deploy_ubuntu.sh` on the Ubuntu EC2 instance to automate steps 6, 8, 9, 11, and 12.)*
14. **Enable HTTPS (with a Domain Name):**
    ```bash
    sudo certbot --nginx -d yourdomain.com -d www.yourdomain.com
    ```
    Then remove `ALLOW_HTTP_SESSION=true` from `.env` and run `sudo systemctl restart movie-magic`.

---

## Troubleshooting

- **`NoCredentialsError` / Unable to locate credentials on EC2:** Verify `MovieMagicEC2Role` is attached to the EC2 instance under **Actions -> Security -> Modify IAM role**, and confirm `FLASK_ENV=production` is set in `.env`.
- **`AccessDeniedException` on DynamoDB or SNS:** Verify the AWS account ID and region in `deployment/iam-policy-least-privilege.json` match your tables (`MovieMagic_*` including `/index/*`) and your `MovieMagicNotifications` SNS Topic ARN.
- **SNS confirmation emails not arriving:** Confirm you clicked **Confirm subscription** in the initial AWS SNS email, check spam/junk folders, and verify `SNS_TOPIC_ARN` in `.env` matches the exact Topic ARN.
- **`502 Bad Gateway` from Nginx:** Check the Gunicorn service logs with `sudo systemctl status movie-magic` and `sudo journalctl -u movie-magic -n 50 --no-pager`.
- **CSRF or login session keeps resetting over plain HTTP:** Set `ALLOW_HTTP_SESSION=true` in `.env` while testing over `http://YOUR_EC2_PUBLIC_IP`, then remove it once HTTPS via Certbot is active.
- **Local demo mode resets bookings after restart:** Demo mode uses an in-memory `moto` mock (`USE_MOCK_AWS=true` or auto-detected locally without AWS credentials). Connect real DynamoDB or DynamoDB Local (`DYNAMODB_ENDPOINT_URL`) for persistent storage.
