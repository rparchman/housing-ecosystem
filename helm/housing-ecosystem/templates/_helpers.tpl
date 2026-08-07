{{- define "housing-ecosystem.apiName" -}}
{{ .Values.global.appName }}-api
{{- end }}

{{- define "housing-ecosystem.schedulerName" -}}
{{ .Values.global.appName }}-scheduler
{{- end }}

{{- define "housing-ecosystem.apiServiceName" -}}
{{ .Values.global.appName }}-api-service
{{- end }}

{{- define "housing-ecosystem.webName" -}}
{{ .Values.global.appName }}-web
{{- end }}

{{- define "housing-ecosystem.webServiceName" -}}
{{ .Values.global.appName }}-web-service
{{- end }}

{{- define "housing-ecosystem.countyAgentName" -}}
{{ .Values.global.appName }}-county-agent
{{- end }}

{{- define "housing-ecosystem.countyAgentServiceName" -}}
{{ .Values.global.appName }}-county-agent-service
{{- end }}

{{- define "housing-ecosystem.cicdAgentName" -}}
{{ .Values.global.appName }}-cicd-agent
{{- end }}

{{- define "housing-ecosystem.cicdAgentServiceName" -}}
{{ .Values.global.appName }}-cicd-agent-service
{{- end }}

{{- define "housing-ecosystem.monitorAgentName" -}}
{{ .Values.global.appName }}-monitor-agent
{{- end }}

{{- define "housing-ecosystem.monitorAgentServiceName" -}}
{{ .Values.global.appName }}-monitor-agent-service
{{- end }}

{{- define "housing-ecosystem.computeAgentName" -}}
{{ .Values.global.appName }}-compute-agent
{{- end }}

{{- define "housing-ecosystem.computeAgentServiceName" -}}
{{ .Values.global.appName }}-compute-agent-service
{{- end }}

{{- define "housing-ecosystem.storageAgentName" -}}
{{ .Values.global.appName }}-storage-agent
{{- end }}

{{- define "housing-ecosystem.storageAgentServiceName" -}}
{{ .Values.global.appName }}-storage-agent-service
{{- end }}

{{- define "housing-ecosystem.procurementAgentName" -}}
{{ .Values.global.appName }}-procurement-agent
{{- end }}

{{- define "housing-ecosystem.procurementAgentServiceName" -}}
{{ .Values.global.appName }}-procurement-agent-service
{{- end }}

{{- define "housing-ecosystem.marketingAgentName" -}}
{{ .Values.global.appName }}-marketing-agent
{{- end }}

{{- define "housing-ecosystem.marketingAgentServiceName" -}}
{{ .Values.global.appName }}-marketing-agent-service
{{- end }}

{{- define "housing-ecosystem.riskAgentName" -}}
{{ .Values.global.appName }}-risk-agent
{{- end }}

{{- define "housing-ecosystem.riskAgentServiceName" -}}
{{ .Values.global.appName }}-risk-agent-service
{{- end }}
