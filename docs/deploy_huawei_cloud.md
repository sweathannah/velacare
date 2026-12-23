# Deploying the cloud platform on Huawei Cloud

## 1. Database: RDS for MySQL (recommended: matches the pitch slide, pure-Python driver)
1. Console → RDS → Buy DB instance → MySQL 8.0, same **region + VPC** as the ECS.
2. Create database `mamashield` and a user `mamashield` with a strong password.
3. Allow the ECS security group on port 3306. Use the RDS **private IP**.
4. `DATABASE_URL=mysql+pymysql://mamashield:PASSWORD@RDS_PRIVATE_IP:3306/mamashield?charset=utf8mb4`

Tables are created automatically on first start.

**GaussDB instead?** It is PostgreSQL-compatible. Uncomment `psycopg2-binary` in `cloud/requirements.txt` and use
`postgresql+psycopg2://USER:PASSWORD@HOST:8000/mamashield`. If authentication fails, it is usually GaussDB's
SHA-256 password method. Use Huawei's GaussDB psycopg2 build, or set the user to MD5-compatible auth.

## 2. ECS
1. Console → ECS → Ubuntu 22.04, 2 vCPU / 4 GB is plenty. Attach an EIP. Security group: allow 22, 80, 443.
2. On the server:
   ```bash
   sudo apt update && sudo apt install -y docker.io nginx certbot python3-certbot-nginx git
   git clone https://github.com/<you>/mamashield.git && cd mamashield/cloud
   cp .env.example .env && nano .env      # DATABASE_URL, SESSION_SECRET, MAMASHIELD_QR_KEY, KIT_API_KEY, COOKIE_SECURE=1
   sudo docker build -t mamashield-cloud .
   sudo docker run -d --name mamashield --restart unless-stopped --env-file .env -p 127.0.0.1:8000:8000 mamashield-cloud
   ```
3. nginx reverse proxy (`/etc/nginx/sites-available/mamashield`):
   ```nginx
   server {
     server_name your-domain.ng;
     location / { proxy_pass http://127.0.0.1:8000; proxy_set_header Host $host;
                  proxy_set_header X-Forwarded-For $remote_addr; proxy_set_header X-Forwarded-Proto $scheme; }
   }
   ```
   `sudo ln -s /etc/nginx/sites-available/mamashield /etc/nginx/sites-enabled/ && sudo certbot --nginx -d your-domain.ng`

**HTTPS is required.** Phone browsers only allow camera access on HTTPS (or localhost). Without a domain,
upload-image scanning still works over plain HTTP.

## 3. Point the kits at it
On each PHC laptop: `MAMASHIELD_CLOUD_URL=https://your-domain.ng`, `MAMASHIELD_KIT_KEY=<KIT_API_KEY>`,
`MAMASHIELD_QR_KEY=<same key as cloud>`.
