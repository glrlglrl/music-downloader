plugins {
    id("com.android.application") version "8.5.2" apply false
    id("org.jetbrains.kotlin.android") version "1.9.24" apply false
    id("com.chaquo.python") version "16.0.0" apply false
}

val extBuildRoot = System.getenv("ANDROID_BUILD_OUT")
if (!extBuildRoot.isNullOrBlank()) {
    allprojects {
        layout.buildDirectory.set(file("$extBuildRoot/${project.name}"))
    }
}
