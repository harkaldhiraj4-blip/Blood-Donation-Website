# PulseConnect — Blood Donation & Blood Bank Platform

Full-stack web application connecting **voluntary blood donors**, **patients/hospitals**, and **connected blood banks** with automatic location-based matching and direct calling.

## Key Features
- **Blood Request Card (Patient & Hospital)**: Enter patient name, hospital, blood group needed, urgency, units, and area/GPS location. Automatically fetches compatible **voluntary donors** and **connected blood banks** nearby, sorted by exact blood match and Haversine distance.
- **Direct Call**: One-click `tel:` calling and copy-number actions for every matched donor and blood bank.
- **Voluntary Donor Sign-In & Digital Donor Card**: Account sign-in/registration capturing name, mobile number, email, blood group, area/GPS location, explicit voluntary consent, and disease/health screening information (with automatic medical deferral checks and live availability toggle).
- **Connected Blood Banks Network**: Live 8-group unit inventory, one-click unit reservation, and a form to connect new blood banks to the network.
- **Designable Theme Customizer**: Switch between Crimson, Coral, Clinical Teal, and Deep Plum palettes live in the top bar.

## Run Locally
```powershell
cd C:\Users\Asus\.gemini\antigravity\scratch\blood-donation-platform
python app.py
```
Open `http://127.0.0.1:5050` in your browser.

Demo Donor Sign-In:
- **Email**: `aarav.sharma@example.com`
- **Password**: `donor123`

## Run Tests
```powershell
python -m unittest discover -s tests -v
```

## Deploy on Render (Free)
1. Push this project to a GitHub repository.
2. In Render, choose **New +** → **Blueprint**, connect the repository, and apply the configuration from `render.yaml`.
3. Wait for the deploy to finish, then open the service URL shown in the Render dashboard.

The free web service may spin down when idle, so the first request after inactivity can take a little longer. This app uses SQLite, and the free service's local filesystem is ephemeral: data entered into the app can be lost when Render restarts or redeploys it. Use this free deployment for demos/testing only, not for real donor or patient data.
