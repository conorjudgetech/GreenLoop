# Deployment

GreenLoop runs on Azure as one container app (the API and the built web app together) beside a PostgreSQL server, both in North Europe when the subscription allows it. The app calls the existing Azure OpenAI resource `greenloop-openai` with its own managed identity. GitHub Actions signs in to Azure through OpenID Connect, so no Azure password is stored anywhere.

## Steps

Type these in Terminal on the Mac, one numbered step at a time and in this order. They work the same in zsh and bash. From step 2 on, run them inside the clone.

1. Check the two command line tools and their sign-ins. Install either with `brew install azure-cli gh` if it is missing.

   ```
   az account show --query name -o tsv
   gh auth status
   ```

   The first prints the subscription's name. If it does not, run `az login`. If the second says you are not logged in, run `gh auth login`.

2. Get the code: clone this repo and stay on `main`.

   ```
   cd ~/Code
   git clone <the address of this repo> greenloop
   cd greenloop
   ```

   If the clone is already there, `cd ~/Code/greenloop` and `git pull` instead.

3. Create everything in Azure and GitHub once.

   ```
   ./deploy/bootstrap.sh
   ```

   It takes about fifteen minutes the first time. It is safe to run again: anything already there is left as it is. It stops at the first problem, names the step it was on, and never prints a secret. Some subscriptions cannot create PostgreSQL in every region, so it checks North Europe first and takes the next open region in Europe if North Europe is closed. The region it prints is where the database, the registry and the app go. If `greenloop-openai` has no model deployed it stops and says so: deploy a model on it in the Azure portal, then run it again. If there is more than one deployment it takes the first and prints its name; to choose another:

   ```
   AZURE_OPENAI_DEPLOYMENT=<deployment name> ./deploy/bootstrap.sh
   ```

4. Deploy, with the AI and payments simulated.

   ```
   git push origin main:deploy
   sleep 15
   gh run watch "$(gh run list --workflow deploy.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
   ```

   Pushing `main` to the branch `deploy` is what starts a deployment. The run prints the app's address at the end and in its summary. To print it again later:

   ```
   echo "https://$(az containerapp show --resource-group greenloop --name greenloop --query properties.configuration.ingress.fqdn -o tsv)"
   ```

5. Put the app on greenloop.ie.

   The bootstrap ends by printing two DNS records for greenloop.ie. Add both in GoDaddy's DNS settings. Every deployment looks for them, and once both can be seen it adds greenloop.ie to the app with a free certificate from Azure, which can take several minutes, and gives the app https://greenloop.ie as its address in the same run. Until then the app runs on its Azure address and the summary of each run shows the records and what is missing. To do it by hand instead, or to see what is missing:

   ```
   ./deploy/domain.sh
   ```

   The repository variable `APP_HOST` chooses another name, such as `app.greenloop.ie`, and `none` turns the domain off. `APP_HOST=app.greenloop.ie ./deploy/bootstrap.sh` prints the records for that name.

   ```
   gh variable set APP_HOST --body app.greenloop.ie
   ```

   Add passkeys on the devices and the Stripe webhook only once the app answers at https://greenloop.ie. A passkey only works on the host name it was made on, so one made on the `azurecontainerapps.io` address would not work on greenloop.ie. Stripe sends its events to the one address it was given.

6. Turn on the live models. Azure OpenAI is asked first and Gemini second. Gemini is only a fallback, so its key is optional.

   The modes a deployment uses are three lines in `deploy/modes.env`. Change `AI_MODE=simulated` to `AI_MODE=live` there and commit. To make the seller's agent accept the first offer during the demo, change `DEMO_CARELESS_SELLER` to `true` as well. A repository variable of the same name, when there is one, is used in place of the line in the file:

   ```
   gh variable set AI_MODE --body live
   ```

   The Gemini key is a secret:

   ```
   gh secret set GEMINI_API_KEY
   ```

   `gh secret set` asks for the value and does not show it. Secrets can also be added on GitHub's site, under the repository's Settings, Secrets and variables, Actions.

7. Turn on Stripe in test mode. In the Stripe Dashboard, switch to test mode, copy the secret key (it starts `sk_test_`) and add a webhook endpoint at `<the app's address>/api/payments/webhook` for the event `checkout.session.completed`. Copy its signing secret (it starts `whsec_`). Then:

   ```
   gh secret set STRIPE_SECRET_KEY
   gh secret set STRIPE_WEBHOOK_SECRET
   ```

   Then change `PAYMENTS_MODE=simulated` to `PAYMENTS_MODE=stripe` in `deploy/modes.env` and commit.

   With a test key, putting the demo data back to the start (step 9) gives every demo business Stripe's test Visa ending 4242, so the one-tap hold works at once. With a live key it gives them no card and makes nothing in Stripe.

8. Deploy again so the app picks up steps 5, 6 and 7. A push of the same commit starts nothing, so run the last deployment again:

   ```
   gh run rerun "$(gh run list --workflow deploy.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
   sleep 15
   gh run watch "$(gh run list --workflow deploy.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
   ```

   The summary of the run says which AI and payments it used. After new commits on `main`, deploy them with step 4 instead. If that push is refused, `git push --force origin main:deploy` replaces what is on `deploy`.

9. Put the demo data back to the start. Do this after step 8 and before every demo.

   ```
   ./deploy/reset.sh
   ```

   It asks the running app to empty its database and seed it again. The seeded businesses keep their ids, so devices stay signed in, and the passkeys saved for them are kept. So is what an owner connected: an assistant's link, a till at Square and a seller's Stripe account. A passkey can only be removed in the app with that passkey, so if a device loses one, remove them all with:

   ```
   ./deploy/reset.sh --forget-passkeys
   ```

10. Set up the bin scale. The Pi needs the app's address and its device key. This prints the key:

    ```
    az containerapp secret show --resource-group greenloop --name greenloop --secret-name device-key --query value -o tsv
    ```

    Then follow `pi/README.md`. The Pi names Áine's Café by her sign-in email, so it keeps working after step 9.

11. Compare the models (optional). GitHub starts a workflow by hand only from a file on the default branch, which here is `main`.

    ```
    gh workflow run compare-models.yml --ref main
    ```

    It signs in to Azure the same way as the deployment, with no key. The table is in the run's summary. A deployment can also be started by hand, choosing the AI and payments on the spot:

    ```
    gh workflow run deploy.yml --ref main -f ai=live -f payments=live
    ```

12. Check the deployed app against the real services (optional). Not during a rehearsal: the journey job puts the demo data back to the start before it runs and leaves a Thursday morning after it (three cafés' coffee grounds on Frank's round, six café chairs waiting on Áine's approval and four evening bags).

    ```
    git push origin main:checks
    ```

    Three jobs run side by side and write what they found in the run's summary. Payments runs the app's payment code against Stripe's test mode with `STRIPE_SECRET_KEY`, or passes with a note when there is none. Models is step 11's comparison with its default models. Journey resets the demo data, runs the browser checks against the app (two agents agree a price, a bag is ordered and collected, a card is removed and added, a passkey approves a deal) and resets it again, pass or fail. They never sign in as the café, the grower, the farm or the workshop; the original boards journey runs as the café and the workshop only while both are without a passkey and everything is simulated. To read the last run: `gh run view --log "$(gh run list --workflow checks.yml --limit 1 --json databaseId --jq '.[0].databaseId')"`.

## What the bootstrap creates

| Resource | Name | Tier |
| --- | --- | --- |
| Resource group | `greenloop` | North Europe. Left as it is when it already exists |
| Identity for GitHub Actions | `greenloop-github` | Contributor on `greenloop` only, AcrPush on the registry, Cognitive Services OpenAI User on `greenloop-openai` for the model comparison. Trusts this repo on `main`, `deploy` and `checks` |
| PostgreSQL Flexible Server | `greenloop-db-<id>` | Burstable B1ms, 32 GiB, PostgreSQL 16, open to Azure services only |
| Database | `greenloop` | |
| Container registry | `greenloop<id>` | Basic |
| Container Apps environment | `greenloop-env` | Consumption, no log workspace |
| Identity for the app | `greenloop-app` | AcrPull on the registry, Cognitive Services OpenAI User on `greenloop-openai` |
| GitHub secrets | | `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `DATABASE_URL`, `JWT_SECRET`, `DEVICE_KEY`, `RESET_KEY` |
| GitHub variables | | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT` |

`<id>` is the first eight characters of the subscription id, because both names must be unique across Azure.

The workflow creates the container app `greenloop`: one replica of 0.5 vCPU and 1 GiB, HTTPS from outside, demo data on.

## Cost

What is billed, by the tiers above:

| Resource | Billed for |
| --- | --- |
| PostgreSQL B1ms | Every hour the server exists, plus its 32 GiB of storage each month |
| Container registry Basic | A fixed amount each day, with 10 GB of storage included |
| Container app | Each second the replica runs, by vCPU and memory. Azure's page gives 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests a month free for each subscription |
| Logs | Nothing, as the environment keeps no log workspace. `az containerapp logs show -g greenloop -n greenloop --follow` still streams the app's output |

Azure's pricing pages load their figures in the browser, so they are not written here. For today's figures in euro for North Europe, from Azure's own retail price list:

```
./deploy/prices.sh
```

On a Visual Studio subscription the `DevTestConsumption` rows are the ones that apply where they appear. Pricing pages: [PostgreSQL Flexible Server](https://azure.microsoft.com/en-us/pricing/details/postgresql/flexible-server/), [Container Registry](https://azure.microsoft.com/en-us/pricing/details/container-registry/), [Container Apps](https://azure.microsoft.com/en-us/pricing/details/container-apps/).

To stop all charges: `az group delete --name greenloop`.

## Settings

Every setting the app reads, and where the deployed app gets it.

| Setting | Where it comes from |
| --- | --- |
| `ENV`, `WEB_DIR` | The image: `production` and `/app/web` |
| `DEMO_MODE` | The workflow: `true` |
| `AI_MODE`, `PAYMENTS_MODE` | The workflow: the form when started by hand, otherwise the repository variable of the same name, otherwise the line in `deploy/modes.env` |
| `DATABASE_URL`, `JWT_SECRET`, `DEVICE_KEY` | Secrets the bootstrap stores |
| `RESET_KEY` | A secret the bootstrap stores. With it and `DEMO_MODE`, `POST /api/demo/reset` puts the demo data back to the start. Without it there is no such address |
| `PUBLIC_URL`, `CORS_ORIGINS` | The workflow: the domain once the deployment has bound it (greenloop.ie, or the repository variable `APP_HOST`), otherwise the app's own Azure address |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT` | Variables the bootstrap stores |
| `AZURE_CLIENT_ID` | The workflow: the client id of `greenloop-app`, so the app signs in to Azure OpenAI as that identity. Read by the Azure library, not by the app's own settings |
| `AI_READ_ORDER`, `AI_MOVE_ORDER` | Repository variables. `azure,gemini` when unset |
| `DEMO_CARELESS_SELLER` | The repository variable of that name, otherwise the line in `deploy/modes.env` |
| `PASSKEYS` | Repository variable. `optional` when unset. `required` means a deal with a price cannot be reserved or approved without a passkey |
| `GEMINI_API_KEY`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Secrets you add by hand. Left out of the app when not there |
| `BCRYPT_ROUNDS` | Not needed: `12` by default |
| `GEOCODER_URL` | Not needed: komoot's public Photon server by default, which suggests addresses as people type, within fair use. Set it empty to switch the address lookup off without a new release; addresses are then placed by their Dublin district |
| `GOOGLE_CLIENT_ID`, `MICROSOFT_CLIENT_ID` | Repository variables. Each sign-in button shows only when its client id and secret are both there |
| `GOOGLE_CLIENT_SECRET`, `MICROSOFT_CLIENT_SECRET` | Secrets you add by hand. The redirect address to register with each is `{PUBLIC_URL}/api/auth/google/callback` or `{PUBLIC_URL}/api/auth/microsoft/callback` |
| `OPERATOR_EMAILS` | Repository variable. The sign-in emails, separated by commas, of the accounts that see the operator page. Nobody sees it when unset |
| `AZURE_OPENAI_KEY` | Not needed: the app signs in with its identity instead |
| `SQUARE_MODE`, `SQUARE_APP_ID` | Repository variables. Left out of the app when not there, so the till is simulated |
| `SQUARE_APP_SECRET` | A secret you add by hand. Passed with `SQUARE_APP_ID` when both are there |
| `SQUARE_BASE_URL` | Not needed: Square's sandbox by default |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `MAIL_FROM` | Repository variables, passed when `SMTP_HOST` is there. Without it no email is sent: each collection pass is kept in the outbox on the operator page as Not sent. `SMTP_PORT` is `587` when unset and upgrades with STARTTLS. `465` uses TLS from the start. `MAIL_FROM` is `GreenLoop <hello@greenloop.ie>` when unset |
| `SMTP_PASSWORD` | A secret you add by hand, passed with `SMTP_HOST`. Used with `SMTP_USER` to sign in to the mail server |
| `GOPHR_API_KEY` | A secret you add by hand. A key that starts with `sand-` books couriers in Gophr's sandbox and any other key books real ones. Without it, quotes and bookings come from a stand-in that prices by distance |

## Assistant connector

An owner can use GreenLoop from an assistant app that takes custom MCP connectors. The connector has two tools: `tell_greenloop`, which lists what the business has or asks for what it needs, and `today`, which reads what needs the owner and what is booked for collection. Approvals and payments stay in the app.

- The link is `{PUBLIC_URL}/api/mcp/{key}`. The owner makes it in Settings under Assistant connector with Create link. It is shown once. GreenLoop keeps only a SHA-256 hash of the key. Turn off removes it. To replace it, turn it off and create a new link.
- To add it, open the assistant app's connector settings, add a custom connector, paste the link as its address and choose no sign-in.
- The connector only answers requests whose `Host` is the one in `PUBLIC_URL`, so `PUBLIC_URL` must be the address people use.
- The access log shows `/api/mcp/hidden` in place of the key.

## Known limits

- The connector's link is its key. Anyone who has the link can list and ask for things for that business until the owner turns it off or replaces it. Sign-in by OAuth is the next step.
- Running the bootstrap again when the server exists but GitHub has no `DATABASE_URL` gives the server a new password. Deploy again afterwards.
