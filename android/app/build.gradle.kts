plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Fail fast with clear Arabic/English instructions if google-services.json is missing during assemble/bundle
val googleServicesFile = file("google-services.json")
if (googleServicesFile.exists()) {
    apply(plugin = "com.google.gms.google-services")
} else {
    val taskList = gradle.startParameter.taskNames.joinToString(" ").lowercase()
    if (taskList.contains("assemble") || taskList.contains("bundle")) {
        throw GradleException(
            "Build failed: android/app/google-services.json is missing. " +
                "Download it from Firebase Console -> Project Settings -> Android App (com.taakeed.ops) " +
                "or inject GOOGLE_SERVICES_JSON_BASE64 in GitHub Actions Secrets."
        )
    }
}

val googleWebClientId = (project.findProperty("GOOGLE_WEB_CLIENT_ID") as String?)?.trim()
    ?: System.getenv("GOOGLE_WEB_CLIENT_ID")?.trim()
    ?: ""

val geminiModel = (project.findProperty("GEMINI_MODEL") as String?)?.trim()
    ?: System.getenv("GEMINI_MODEL")?.trim()
    ?: "gemini-2.5-flash"

android {
    namespace = "com.taakeed.ops"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.taakeed.ops"
        minSdk = 26
        targetSdk = 35
        versionCode = 7
        versionName = "2.3.0-prototype-ui"
        buildConfigField("String", "GOOGLE_WEB_CLIENT_ID", "\"$googleWebClientId\"")
        buildConfigField("String", "GEMINI_MODEL", "\"$geminiModel\"")
    }

    signingConfigs {
        create("release") {
            storeFile = System.getenv("ANDROID_KEYSTORE_PATH")?.let { file(it) }
            storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("ANDROID_KEY_ALIAS")
            keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
        }
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            if (System.getenv("ANDROID_KEYSTORE_PATH") != null) {
                signingConfig = signingConfigs.getByName("release")
            }
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.10.01"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.9.0")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")

    // Firebase Spark SDKs — Single Source of Truth + Firebase AI Logic (Gemini Developer API) + App Check
    implementation(platform("com.google.firebase:firebase-bom:33.15.0"))
    implementation("com.google.firebase:firebase-auth")
    implementation("com.google.firebase:firebase-firestore")
    implementation("com.google.firebase:firebase-ai")
    implementation("com.google.firebase:firebase-appcheck-playintegrity")
    debugImplementation("com.google.firebase:firebase-appcheck-debug")

    // Official Android Credential Manager for Native Gmail Sign-In
    implementation("androidx.credentials:credentials:1.3.0")
    implementation("androidx.credentials:credentials-play-services-auth:1.3.0")
    implementation("com.google.android.libraries.identity.googleid:googleid:1.1.1")
}
