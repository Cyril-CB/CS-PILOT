# Durcissement de la récupération et des réponses HTTP

## Mot de passe oublié

Dans **Configuration email**, renseigner l'adresse publique HTTPS de CS-PILOT
(exemple : `https://cs-pilot.mon-centre.fr`) et activer SMTP. En l'absence de
cette configuration, demander à la direction une réinitialisation administrative.
Les liens secrets ne sont jamais construits avec l'en-tête Host de la requête.

La demande ne change pas le mot de passe, ne déconnecte pas les sessions en
cours et ne révèle pas si l'identifiant possède une adresse email. Aucun mot
de passe n'est envoyé par email. Le lien est signé, expire après 30 minutes et
est lié au compte actif, à l'email courant et au compteur de session. Ouvrir
le lien ne le consomme pas (y compris les robots de lecture de courriels).

La confirmation exige un POST protégé par CSRF et un nouveau mot de passe
conforme. L'écriture transactionnelle révoque les anciens cookies et rend le
lien utilisé ainsi que les autres liens de l'ancienne version inutilisables.
Le salarié doit se reconnecter. Les liens ne sont pas conservés en base ni
dans les journaux applicatifs métier et n'imposent aucune migration SQLite.

## Réponses HTTP

L'application ajoute `X-Content-Type-Options: nosniff`,
`X-Frame-Options: SAMEORIGIN`, `Content-Security-Policy: frame-ancestors 'self'`
et `Referrer-Policy: strict-origin`. Les aperçus internes restent autorisés ;
cette CSP ne constitue pas une protection complète contre les injections de
scripts. HSTS (`max-age=31536000`, sans sous-domaines) est ajouté seulement
aux requêtes HTTPS reconnues par Flask.

Les sauvegardes SQLite et ZIP téléchargées portent
`Cache-Control: private, no-store, max-age=0`, `Pragma: no-cache` et
`Expires: 0`. Cela ne supprime pas un fichier sauvegardé volontairement par
un utilisateur autorisé.

## Vérification de l'hébergement Nginx

À effectuer par l'administrateur du serveur avant mise en production ; aucun
changement de configuration Nginx n'est automatisé par cette modification.

- Vérifier que le service Flask/Waitress n'est pas directement accessible
  depuis Internet et que seule la chaîne de proxys de confiance peut lui
  transmettre les en-têtes `X-Forwarded-*`. Le mode `BEHIND_PROXY=true`
  suppose exactement un proxy fiable devant Flask.
- Nginx doit rediriger le HTTP vers HTTPS, transmettre le protocole et l'hôte
  réellement vérifiés au backend, sans accepter des valeurs arbitraires du
  client, et ne pas servir le répertoire de données ou de sauvegardes.
- Ne pas enregistrer les chaînes de requête dans les logs pour
  `/reinitialiser-mot-de-passe` : un lien secret pourrait sinon apparaître
  dans les journaux HTTP. Par exemple, définir dans le contexte `http` un
  format `log_format cspilot_sans_arguments '$remote_addr $request_method $uri $status';`
  et l'utiliser pour le site (ou la route dédiée, en conservant ses règles
  de proxy). Ne pas inclure `$request`, `$request_uri`, `$args` ou
  `$http_referer` dans ces logs.
- Ne pas faire de cache proxy des réponses authentifiées, en particulier les
  sauvegardes ; ne pas ignorer ni remplacer leurs directives Cache-Control.
- Vérifier sur l'instance HTTPS les en-têtes des réponses réussies et
  d'erreur, ainsi que l'absence de doublons contradictoires. Les erreurs
  générées exclusivement par Nginx doivent recevoir leurs propres en-têtes
  de sécurité (directive `add_header ... always` si nécessaire).
- Valider les modifications du serveur avec `nginx -t` avant tout rechargement
  et vérifier en préproduction la récupération par email et les aperçus
  intégrés, sans utiliser de données réelles.

Les contrôles HTTP locaux ne prouvent pas la configuration du serveur réel.
