variable "app_name" {
  type    = string
  default = "recall"
}

variable "repo_url" {
  description = "HTTPS URL of the GitHub repository"
  type        = string
}

variable "branch" {
  type    = string
  default = "main"
}

variable "firebase_project_id" {
  description = "Firebase project whose ID tokens the API accepts"
  type        = string
  default     = "recall-ucu-edu"
}

variable "render_plan" {
  description = "Render instance plan. The provider documents paid plans (starter+); if it rejects \"free\", create the web service in the Render dashboard and keep only Neon here."
  type        = string
  default     = "free"
}

variable "telegram_bot_token" {
  description = "Token from @BotFather. Empty = no Telegram bot. Pass it with TF_VAR_telegram_bot_token, never commit it."
  type        = string
  default     = ""
  sensitive   = true
}

variable "reminders_secret" {
  description = "Shared with the GitHub secret REMINDERS_SECRET; lets the daily job send review reminders. Empty = off."
  type        = string
  default     = ""
  sensitive   = true
}
