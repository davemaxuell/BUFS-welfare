# Let students sign in with Google

With two settings the app has accounts. A student then signs in with Google before they ask. Without the settings nobody signs in, and every browser is a student of its own. [Account](../features/account.md#signing-in-with-google) says what a student sees.

You must register the app yourself, because it then belongs to your Google account. The labels below are from Google's pages on [the consent screen](https://developers.google.com/workspace/guides/configure-oauth-consent) and on [clients](https://support.google.com/cloud/answer/15549257), read on 30 December 2026. Nobody has gone through these steps for this app yet. The tests use a made-up Google.

## Know what changes with the first sign-in

**The chats and the profile of a browser move into the account that signs in there first.** On your own computer, sign in first with the account that is to keep your chats. If that account has a profile already, that one stays and the profile of the browser is deleted.

**Switch the accounts on before the first student comes.** Somebody who used the app before can see and delete their old chats only after they have signed in in the same browser.

A student who has never signed in can still read the notices, the calendar and the privacy page. Everything else asks for the sign-in.

## Register the app with Google

Google wants [a project of its own for each stage](https://developers.google.com/identity/protocols/oauth2/policies). Make one for trying it at home, and later another one for the public server.

1. Open the [Google Cloud console](https://console.cloud.google.com/) and create a project.
2. Go to **Menu**, **Google Auth platform**, **Branding**. If Google says that the platform is not configured yet, click **Get started**.
3. Fill in **App name** and **User support email**. Students can write to that address, so choose one that they may see. Click **Next**.
4. Choose **External**, so that every Google account can sign in. Click **Next**.
5. Fill in the address at which Google can reach you. Click **Next**.
6. Agree to the policy. Click **Continue**, then **Create**.
7. Go to **Clients** and click **Create client**. Choose **Web application** as the type.
8. Add the address to which Google sends the student back, under **Authorized redirect URIs**. It must match letter by letter.

   | Where the app runs | Address |
   | --- | --- |
   | Your own computer | `http://127.0.0.1:7861/account/google/done` |
   | A server | `https://assistant.example.edu/account/google/done`, with your own host name |

9. Click **Create**. Google shows the client ID and the client secret. Copy both now, because Google shows the full secret only once. If you lose it, open the client and click **Add secret**.

You need no list of test users. The app asks only for `openid`, and [Google makes an exception](https://support.google.com/cloud/answer/15549945) for apps that ask for so little.

## Give the app the two settings

Add these lines to `.env` in the project folder. The values here are examples.

```sh
GOOGLE_CLIENT_ID=1234567890-example.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=example-secret
```

The secret is like a password. Never send it to anybody and never put it into Git.

Restart the server. If only one of the two is set, the server does not start and says so.

## Check it

1. Open <http://127.0.0.1:7861/>. With `localhost` in the address Google refuses, unless you have registered that address as well.
2. Write a question and send it. A window asks you to sign in.
3. Sign in. The page comes back and sends the question by itself. This question is **paid**.
4. Open **Recent chats**. Your earlier chats are there.
5. Open the settings and sign out. The chats are gone from the page. Sign in again, and they are back.

If something goes wrong, look at the window of the server. A failed sign-in writes one line that begins with `Google sign-in:`.

| What you see | What to do |
| --- | --- |
| Google shows `redirect_uri_mismatch` | Compare the address in step 8 with the one in your browser. A change at Google can take [from 5 minutes to a few hours](https://support.google.com/cloud/answer/15549257). |
| `Google refused the code (401 invalid_client)` | Copy the ID and the secret again. |
| `Google cannot be reached` | Check the internet connection of the server. |
| `the answer is too old. Is the clock of this computer right?` | Set the clock of the server. |
| `a browser came back that had not left from here` | Try once more. This happens if a student needs more than 10 minutes, or opens an old address. |

## Before you open it to real students

- Put the app behind HTTPS. [Host the service](host.md) says how. Google accepts plain HTTP only for your own computer.
- Google asks an app for the public to have [a home page with a description, and with links to the terms of service and the privacy policy](https://developers.google.com/identity/protocols/oauth2/policies). The page must be on a domain that you own and that Google has verified. The app has a privacy page and no terms of service yet.
- Click **Publish app** under **Audience**.
- Let Google verify the name of the app under **Branding**. Until then students see [only the domain](https://support.google.com/cloud/answer/15549049) at the sign-in and not the name.
- Try the sign-in from KakaoTalk on a phone. Google refuses its sign-in inside other apps, so the window says how to open the page in Chrome or Safari. Nobody has tried this on a real phone yet.
- Anybody with a Google account can sign in, also somebody who does not study at BUFS. The amounts for one day limit what that can cost.

Google deletes a client that nobody has used for six months, and writes to you 30 days before.

## Take the accounts away again

Remove the two lines from `.env` and restart the server.

- A browser that is signed in goes on seeing the chats of its account, for as long as it keeps its cookie.
- Every other browser is a student of its own again. This includes a browser whose 90 days were over.
- Nobody can sign in. So a student who loses the cookie cannot reach the chats until you put the settings back. Nothing is deleted. Then everybody who is still signed in has 90 days again.
