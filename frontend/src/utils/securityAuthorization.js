// A case starts with ndt_status={}. Only a signed, successful Ñandutest
// consultation can mark the authorization as verified by the backend.
export function authorizationPresentation(status, taskId) {
  if (!taskId) {
    return { consulted: false, missingDomain: false, label: 'Sin vincular', shortLabel: 'Sin vincular' }
  }
  const consulted = status?.authorization_verification === 'consulted'
  if (!consulted) {
    return {
      consulted: false, missingDomain: false,
      label: 'Autorización pendiente de verificar',
      shortLabel: 'Sin verificar',
    }
  }
  const missingDomain = status.authorization_issue === 'missing_approved_domain'
  if (missingDomain) {
    return {
      consulted: true, missingDomain: true,
      label: 'Sin dominio aprobado en Ñandutest',
      shortLabel: 'Sin dominio aprobado',
    }
  }
  if (status.approved === true && status.approved_domain) {
    return { consulted: true, missingDomain: false, label: 'Autorizada', shortLabel: 'Autorizada' }
  }
  return {
    consulted: true, missingDomain: false,
    label: 'Pendiente de aprobación en Ñandutest',
    shortLabel: 'Pendiente',
  }
}
