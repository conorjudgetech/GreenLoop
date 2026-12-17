# Bin scale sender

A Raspberry Pi reads a DYMO M10 scale over USB and posts the bin's weight to GreenLoop each time it settles on a new value. It needs only Python 3, which Raspberry Pi OS already has.

1. Print the device key on the Mac. The Pi sends it with every reading.

   ```
   az containerapp secret show --resource-group greenloop --name greenloop --secret-name device-key --query value -o tsv
   ```

2. Copy this folder to the Pi and run the installer, from the clone on the Mac. Use the Pi's own user and name.

   ```
   scp -r pi <user>@<pi name>.local:greenloop-pi
   ssh -t <user>@<pi name>.local sudo sh greenloop-pi/install.sh
   ```

   It asks once for the app's address and the device key, keeps them in `/etc/greenloop-sender.env` where only root can read them, and starts the sender as a service that comes back after a restart. Running it again updates the sender and keeps the address and key.

3. Plug in the scale, turn it on and watch the readings on the Pi.

   ```
   journalctl -u greenloop-sender -f
   ```

   Each settled change of more than 50 g prints `Sent 2.1 kg: 202`. To see what the scale itself reports, with nothing sent:

   ```
   sudo python3 /opt/greenloop/sender.py --print
   ```

   Run the scale on the Pi's USB power with no batteries in. The M10 switches itself off three minutes after the last change in weight and sends a reading of 0 kg as it does. With batteries in, it then sends nothing until its cable is pulled out and pushed back in. Without them, switching it on again is enough. It zeroes with whatever is on the plate when it is switched on, so switch it on with the empty bin on it.

4. The sender posts for Áine's Café by her sign-in email, `aine@greenloop.example`, which stays the same when the demo data is reset. For another business add `BUSINESS_EMAIL=<its sign-in email>` to `/etc/greenloop-sender.env` and run `sudo systemctl restart greenloop-sender`.

5. If the scale fails, send one reading by hand on the Pi:

   ```
   sudo sh -c 'set -a; . /etc/greenloop-sender.env; BUSINESS_EMAIL=${BUSINESS_EMAIL:-aine@greenloop.example} python3 /opt/greenloop/sender.py --weight 2.1'
   ```
